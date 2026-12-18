import queue
import tempfile
import threading
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

from unittest.mock import Mock
from owrx.dtmb_video import ProgramStream
from owrx.dtmb_guide import guide
from owrx.dtmb_recording import TransportRecording
from owrx.observation import ObservationManager


class TelevisionTest(unittest.TestCase):
    def test_stalled_encoder_is_reaped(self):
        stream = ProgramStream(201, 0)
        proc = Mock()
        done = Mock()
        done.wait.return_value = False
        stream.last_output = -31
        stream.monitor(proc, done)
        proc.kill.assert_called_once_with()

    def test_backpressure_is_per_viewer(self):
        stream = ProgramStream(201, 0)
        slow, live = queue.Queue(1), queue.Queue(1)
        stream.clients.update((slow, live))
        stream.distribute(b"init")
        stream.distribute(b"first")
        self.assertEqual(live.get_nowait(), b"first")
        stream.distribute(b"second")
        self.assertEqual(live.get_nowait(), b"second")
        self.assertEqual(stream.clients, {live})
        self.assertFalse(stream.stop.is_set())

    def test_server_recording(self):
        stream = queue.Queue()
        mux = SimpleNamespace(stop=threading.Event(), clients={stream})
        packet = b'G' + bytes(187)
        stream.put(packet[:33])
        stream.put(packet[33:] + packet)

        @contextmanager
        def subscribe():
            try:
                yield mux, stream
            finally:
                mux.clients.remove(stream)

        request = SimpleNamespace(analysis=None, container="ts", max_bytes=377, duration=0)
        with tempfile.TemporaryDirectory() as directory:
            job = ObservationManager().start(
                request, TransportRecording(subscribe(), 554000000, 0), Path(directory))
            job.thread.join(3)
            self.assertEqual(job.status()["reason"], "capture_limit")
            self.assertEqual((Path(directory) / (job.id + ".ts")).read_bytes(), packet * 2)
            self.assertFalse(mux.clients)

    def test_present_event(self):
        title = b'\x15' + '新闻'.encode()
        body = b'zho' + bytes([len(title)]) + title + b'\x00'
        descriptor = bytes([0x4d, len(body)]) + body
        event = bytes.fromhex("0001 ea60 193000 003000 80") + bytes([len(descriptor)]) + descriptor
        section = bytes.fromhex("0007 c1 00 00 0001 0001 00 4e") + event + bytes(4)
        ts = bytes.fromhex("47401210 00 4ef0") + bytes([len(section)]) + section
        self.assertIn("19:30 新闻", guide(ts.ljust(188, b'\xff'))[7][0])
