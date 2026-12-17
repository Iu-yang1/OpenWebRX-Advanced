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


    def test_two_concurrent_recordings_are_independent(self):
        class Adapter:
            def __init__(self, payload, release):
                self.payload = payload
                self.release = release
                self.opened = Event()
            def open(self, halt):
                self.opened.set()
                return SignalDescriptor("if", "cf32_le", 12000, 14074000, "sdr")
            def read(self):
                if not self.release.wait(3):
                    raise RuntimeError("fixture timeout")
                return self.payload
            def cancel(self):
                self.release.set()
            def close(self):
                pass
        request = CaptureRequest.parse({"source_id":"sdr","kind":"if","duration":0,"max_bytes":65536}, 65536)
        with tempfile.TemporaryDirectory() as directory:
            release = Event()
            manager = ObservationManager(2)
            first = Adapter(b"A"*4096, release)
            second = Adapter(b"B"*4096, release)
            a = manager.start(request, first, directory=directory)
            b = manager.start(request, second, directory=directory)
            try:
                self.assertTrue(first.opened.wait(3))
                self.assertTrue(second.opened.wait(3))
                with self.assertRaises(ValueError):
                    manager.start(request, Adapter(b"C"*4096, release), directory=directory)
            finally:
                release.set()
                a.thread.join(5)
                b.thread.join(5)
            for job, expected in ((a, b"A"), (b, b"B")):
                self.assertFalse(job.thread.is_alive())
                self.assertEqual(job.status()["state"], "finished")
                self.assertEqual(job.status()["samples"], 8192)
                self.assertEqual((Path(directory)/(job.id+".sigmf-data")).read_bytes(), expected*65536)


    def test_stereo_wav_and_frame_contract(self):
        desc = SignalDescriptor("af", "ri16_le", 48000, 100000000, "sdr", "bcfm", 2)
        data = struct.pack("<hhhh", 100, -100, 200, -200)
        self.assertEqual(unpack_frame(desc, pack_frame(desc, 0, 0, data)), (0, 0, 2, data))
        self.assertEqual(desc.as_dict()["channels"], 2)
        self.assertEqual(desc.metadata("2026-12-16T00:00:00Z", "stopped")["global"]["core:num_channels"], 2)
        with tempfile.TemporaryDirectory() as directory:
            writer = RecordingWriter(directory, "stereo", desc, "wav")
            writer.write(data, 0)
            files = writer.close("stopped")
            with wave.open(str(Path(directory)/files[0])) as stream:
                self.assertEqual(stream.getnchannels(), 2)
                self.assertEqual(stream.getnframes(), 2)
                self.assertEqual(stream.readframes(2), data)

    def test_broadcast_fm_rate_contract(self):
        for mode in ("wfm", "bcfm"):
            request = CaptureRequest.parse({"source_id":"sdr","kind":"af","mode":mode,"sample_rate":48000,
                "low_cut":-80000,"high_cut":80000}, 100000)
            self.assertEqual(request.sample_rate, 48000)
            with self.assertRaises(ValueError):
                CaptureRequest.parse({"source_id":"sdr","kind":"af","mode":mode,"sample_rate":12000}, 100000)



    def test_iq_recording_uses_standard_sigmf_and_unchanged_bytes(self):
        class Adapter:
            def open(self, halt):
                return SignalDescriptor("iq", "cf32_le", 12000, 145000000, "sdr")
            def read(self):
                return b"X"*2048
            def cancel(self):
                pass
            def close(self):
                pass
        request = CaptureRequest.parse({"source_id": "sdr", "kind": "iq",
                                        "duration": .05, "max_bytes": 10000}, 10000)
        with tempfile.TemporaryDirectory() as directory:
            job = ObservationManager().start(request, Adapter(), directory=directory)
            job.thread.join(5)
            self.assertFalse(job.thread.is_alive())
            self.assertEqual(job.status()["state"], "finished")
            meta = json.loads(next(Path(directory).glob("*.sigmf-meta")).read_text())
            self.assertEqual(meta["global"]["core:datatype"], "cf32_le")
            self.assertEqual(meta["captures"][0]["core:frequency"], 145000000)
            self.assertEqual(meta["annotations"], [])
            self.assertNotIn("core:extensions", meta["global"])
            self.assertNotIn("rf_reference", job.descriptor.as_dict())
            self.assertEqual(next(Path(directory).glob("*.sigmf-data")).read_bytes(), b"X"*4800)
