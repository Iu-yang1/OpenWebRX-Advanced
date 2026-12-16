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


    def test_measured_iq_transport_and_limit(self):
        from owrx.gain_metadata import GainSpan, MeasuredIQBlock

        class Adapter:
            def open(self, halt):
                return SignalDescriptor("iq", "cf32_le", 12000, 145000000, "sdr")
            def read(self):
                return MeasuredIQBlock(b"A"*8192, 0, 7,
                                       (GainSpan(0, 512, 30., True), GainSpan(512, 512, 40., False)))
            def cancel(self):
                pass
            def close(self):
                pass

        request = CaptureRequest.parse({"source_id": "sdr", "kind": "iq",
                                        "duration": .05, "max_bytes": 10000}, 10000)
        messages = []
        job = ObservationManager().start(request, Adapter(), send=messages.append)
        job.thread.join(5)
        self.assertFalse(job.thread.is_alive())
        self.assertEqual(job.status()["state"], "finished")
        self.assertEqual(job.samples, 600)
        metadata = next(m for m in messages if isinstance(m, dict) and m["type"] == "gain_metadata")
        self.assertEqual(metadata["sample_count"], 600)
        self.assertEqual(metadata["spans"][1]["sample_count"], 88)
        self.assertFalse(metadata["spans"][1]["settled"])
        frame = next(m for m in messages if isinstance(m, bytes))
        self.assertEqual(unpack_frame(job.descriptor, frame), (0, 0, 600, b"A"*4800))

    def test_measured_iq_epoch_discontinuity(self):
        from owrx.gain_metadata import MeasuredIQBlock

        class Adapter:
            count = 0
            def open(self, halt):
                return SignalDescriptor("iq", "cf32_le", 12000, 145000000, "sdr")
            def read(self):
                self.count += 1
                return MeasuredIQBlock(b"A"*800, (self.count-1)*100, self.count)
            def cancel(self):
                pass
            def close(self):
                pass

        request = CaptureRequest.parse({"source_id": "sdr", "kind": "iq",
                                        "duration": 0, "max_bytes": 10000}, 10000)
        job = ObservationManager().start(request, Adapter())
        job.thread.join(5)
        self.assertFalse(job.thread.is_alive())
        self.assertEqual(job.status()["state"], "failed")
        self.assertIn("epoch changed", job.reason)


    def test_sigmf_measured_gain_roundtrip(self):
        from owrx.gain_metadata import GainSpan, MeasuredIQBlock
        ref = {"method": "sample_aligned_gain_reference", "reference_gain_db": 30.,
               "offset_db": -25., "uncertainty_db": 1., "provenance": "synthetic"}
        class Adapter:
            index = 0
            def open(self, halt):
                return SignalDescriptor("iq", "cf32_le", 12000, 145000000, "sdr", rf_reference=ref)
            def read(self):
                start = self.index*256
                self.index += 1
                spans = (GainSpan(start, 256, 30., True),) if self.index < 3 else ()
                return MeasuredIQBlock(b"X"*2048, start, 9, spans)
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
            self.assertEqual(meta["global"]["owrx:rf_reference"], ref)
            self.assertTrue(meta["global"]["core:extensions"][0]["optional"])
            self.assertEqual(meta["annotations"], [
                {"core:sample_start": 0, "core:sample_count": 512, "owrx:gain_epoch": 9,
                 "owrx:gain_settled": True, "owrx:gain_db": 30.},
                {"core:sample_start": 512, "core:sample_count": 88, "owrx:gain_epoch": 9,
                 "owrx:gain_settled": False},
            ])
            self.assertEqual(next(Path(directory).glob("*.sigmf-data")).read_bytes(), b"X"*4800)
