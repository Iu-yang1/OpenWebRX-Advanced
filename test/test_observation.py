import json
import struct
import tempfile
import unittest
import wave
from pathlib import Path
from threading import Event
from owrx.signal_stream import SignalDescriptor, pack_frame, unpack_frame, RecordingWriter
from owrx.observation import CaptureRequest, ObservationManager


class SignalStreamTest(unittest.TestCase):
    def test_frame_contract(self):
        desc = SignalDescriptor("if", "cf32_le", 12000, 14074000, "sdr")
        payload = struct.pack("<ffff", 1, -1, 0.5, 0.25)
        frame = pack_frame(desc, 2, 8, payload)
        self.assertEqual(unpack_frame(desc, frame), (2, 8, 2, payload))
        with self.assertRaises(ValueError):
            unpack_frame(desc, frame[:-1])
        with self.assertRaises(ValueError):
            pack_frame(desc, 0, 0, b"x")

    def test_sigmf_and_wav(self):
        for kind, datatype, container, payload in (
            ("if", "cf32_le", "sigmf", struct.pack("<ffff", 1, -1, .5, .25)),
            ("af", "ri16_le", "wav", struct.pack("<hh", 100, -100)),
            ("af", "ri16_le", "sigmf", struct.pack("<hh", 100, -100)),
        ):
            with self.subTest(kind=kind, container=container), tempfile.TemporaryDirectory() as directory:
                desc = SignalDescriptor(kind, datatype, 12000, 14074000, "sdr")
                writer = RecordingWriter(directory, "test", desc, container)
                writer.write(payload, 0)
                with self.assertRaises(ValueError):
                    writer.write(payload, 3)
                files = writer.close("stopped")
                root = Path(directory)
                if container == "wav":
                    with wave.open(str(root / files[0])) as wav:
                        self.assertEqual(wav.getframerate(), 12000)
                        self.assertEqual(wav.readframes(2), payload)
                else:
                    self.assertEqual((root / files[0]).read_bytes(), payload)
                    meta = json.loads((root / files[1]).read_text())
                    self.assertEqual(meta["global"]["core:datatype"], datatype)
                    self.assertEqual(meta["captures"][0]["core:sample_start"], 0)
                    self.assertEqual("core:frequency" in meta["captures"][0], kind != "af")

    def test_background_recording_lifetime_and_exact_sample_limit(self):
        class Adapter:
            def __init__(self):
                self.closed = Event()
            def open(self, halt):
                return SignalDescriptor("if", "cf32_le", 12000, 14074000, "sdr")
            def read(self):
                return b"\0" * 8192
            def cancel(self):
                pass
            def close(self):
                self.closed.set()

        request = CaptureRequest.parse({"source_id":"sdr","kind":"if","frequency":14074000,
                                        "duration":0.05,"max_bytes":10000}, 10000)
        with tempfile.TemporaryDirectory() as directory:
            adapter = Adapter()
            manager = ObservationManager()
            job = manager.start(request, adapter, directory=directory)
            job.thread.join(5)
            self.assertFalse(job.thread.is_alive())
            self.assertTrue(adapter.closed.is_set())
            self.assertEqual(job.status()["samples"], 600)
            self.assertEqual(job.status()["state"], "finished")
            data = next(Path(directory).glob("*.sigmf-data"))
            self.assertEqual(data.stat().st_size, 4800)

    def test_request_limits(self):
        for change in ({"kind":"af","mode":"dab"}, {"max_bytes":1000001}, {"low_cut":1000,"high_cut":500},
                       {"duration":float("nan")}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                CaptureRequest.parse({"source_id":"sdr", **change}, 1000000)
