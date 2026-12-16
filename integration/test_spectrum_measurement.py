import unittest
import numpy as np
from owrx.spectrum_measurement import SpectrumEstimator, db


class SpectrumMeasurementTest(unittest.TestCase):
    def test_full_scale_bin_tone_and_enbw(self):
        n, fs = 4096, 48000
        x = np.exp(2j * np.pi * 231 * np.arange(n) / n)
        for name, enbw in (("rectangular", 1), ("hann", 1.5), ("blackman", 1.72675737), ("flattop", 3.77024645)):
            with self.subTest(window=name):
                est = SpectrumEstimator(fs, n, name)
                power, psd = est.estimate(x)
                i = np.argmax(power)
                self.assertAlmostEqual(est.frequencies[i], 231 * fs / n)
                self.assertAlmostEqual(float(db(power[i])), 0, places=8)
                self.assertAlmostEqual(est.enbw_hz / est.bin_hz, enbw, places=5)
                self.assertAlmostEqual(psd.sum() * est.bin_hz, 1, places=8)
                self.assertAlmostEqual(est.channel_power(psd, -fs/2, fs/2), 1, places=8)

    def test_noise_parseval_and_channel_power(self):
        rng = np.random.default_rng(20261216)
        n, fs = 8192, 48000
        x = (rng.normal(size=n) + 1j * rng.normal(size=n)) * 0.1
        est = SpectrumEstimator(fs, n)
        _, psd = est.estimate(x)
        expected = np.sum(np.abs(x * est.window)**2) / est.window_power
        self.assertAlmostEqual(psd.sum() * est.bin_hz, expected, places=12)
        self.assertAlmostEqual(est.channel_power(np.ones(n), -1000, 2000), 3000)
        self.assertAlmostEqual(est.channel_power(np.ones(n), -fs/2, fs/2), fs)

    def test_occupied_bandwidth_and_empty(self):
        est = SpectrumEstimator(48000, 4800)
        psd = np.where(np.abs(est.frequencies) < 1000, 1.0, 0.0)
        lo, hi, width = est.occupied_bandwidth(psd)
        self.assertAlmostEqual(lo, -985.05)
        self.assertAlmostEqual(hi, 985.05)
        self.assertAlmostEqual(width, 1970.1)
        self.assertIsNone(est.occupied_bandwidth(np.zeros(est.size)))


    def test_streaming_analyzer_sample_clock_and_vbw(self):
        from owrx.signal_stream import SignalDescriptor
        from owrx.spectrum_measurement import StreamingSpectrum
        from owrx.observation import parse_analysis
        desc = SignalDescriptor("if","cf32_le",12000,14074000,"fixture")
        config = parse_analysis({"fft_size":1024,"fps":4,"window":"hann","vbw_hz":1,"include_bins":True})
        analyzer = StreamingSpectrum(desc, config)
        n = np.arange(10000)
        x = (0.1*np.exp(2j*np.pi*64*n/1024)).astype("<c8")
        result = []
        for block in np.array_split(x, 37):
            result.extend(analyzer.push(block.tobytes()))
        self.assertEqual([f["sample_start"] for f in result],[0,3000,6000])
        self.assertAlmostEqual(result[-1]["peak_hz"],14074000+750)
        self.assertAlmostEqual(result[-1]["peak_dbfs"],-20,places=5)
        self.assertAlmostEqual(result[-1]["channel_power_dbfs"],-20,places=5)
        self.assertAlmostEqual(result[-1]["rbw_enbw_hz"],1.5*12000/1024)
        self.assertEqual(len(result[-1]["psd_dbfs_hz"]),1024)

    def test_conditional_rf_reference_and_clipping(self):
        from owrx.signal_stream import SignalDescriptor
        from owrx.spectrum_measurement import StreamingSpectrum
        from owrx.observation import parse_analysis
        desc = SignalDescriptor("iq","cf32_le",1024,14074000,"fixture",rf_reference={"offset_db":-30})
        cfg = parse_analysis({"fft_size":256,"fps":4,"window":"rectangular"})
        analyzer = StreamingSpectrum(desc,cfg)
        x = (.1*np.exp(2j*np.pi*8*np.arange(256)/256)).astype("<c8")
        frame = analyzer.push(x.tobytes())[0]
        self.assertAlmostEqual(frame["channel_power_dbm_estimate"],-50,places=5)
        self.assertTrue(frame["rf_estimate_valid"])
        frame = analyzer.push((x*20).astype("<c8").tobytes())[0]
        self.assertFalse(frame["rf_estimate_valid"])
        self.assertNotIn("peak_dbm_estimate",frame)

    def test_sample_aligned_gain_compensation(self):
        from owrx.spectrum_measurement import GainSpan
        n, fs, start = 4096, 48000, 123456
        x = .02 * np.exp(2j * np.pi * 231 * np.arange(n) / n)
        # Receiver gain jumps by +20 and -10 dB at non-FFT-aligned boundaries.
        edges = (0, 997, 3073, n)
        gains = (30., 50., 20.)
        raw = x.copy()
        spans = []
        for lo, hi, gain in zip(edges[:-1], edges[1:], gains):
            raw[lo:hi] *= 10 ** ((gain - 30.) / 20.)
            spans.append(GainSpan(start + lo, hi - lo, gain, True))
        for window in ("rectangular", "hann", "blackman", "flattop"):
            with self.subTest(window=window):
                est = SpectrumEstimator(fs, n, window)
                tone, psd = est.estimate_gain_corrected(raw, start, spans, 30.)
                expected_tone, expected_psd = est.estimate(x)
                np.testing.assert_allclose(tone, expected_tone, rtol=1e-10, atol=1e-18)
                np.testing.assert_allclose(psd, expected_psd, rtol=1e-10, atol=1e-18)
                self.assertAlmostEqual(float(db(tone.max())), 20*np.log10(.02), places=9)
                self.assertAlmostEqual(est.channel_power(psd, -fs/2, fs/2), .02**2, places=12)
                # Post-FFT scalar correction cannot undo amplitude modulation.
                uncorrected, _ = est.estimate(raw)
                self.assertGreater(abs(float(db(uncorrected.max()) - db(tone.max()))), 1.)

    def test_sample_aligned_gain_noise_and_reference_transfer(self):
        from owrx.spectrum_measurement import GainSpan
        rng = np.random.default_rng(20261216)
        n = 4096
        x = .01 * (rng.normal(size=n) + 1j*rng.normal(size=n))
        raw = x.copy()
        raw[:1024] *= 10 ** (-12 / 20)
        raw[1024:] *= 10 ** (8 / 20)
        spans = [GainSpan(0, 1024, 18., True), GainSpan(1024, 3072, 38., True)]
        est = SpectrumEstimator(48000, n)
        _, psd = est.estimate_gain_corrected(raw, 0, spans, 30.)
        _, expected = est.estimate(x)
        np.testing.assert_allclose(psd, expected, rtol=1e-10, atol=1e-18)
        _, shifted = est.estimate_gain_corrected(raw, 0, spans, 40.)
        np.testing.assert_allclose(shifted, 10 * expected, rtol=1e-10, atol=1e-18)

    def test_gain_metadata_rejects_uncertain_frames(self):
        from owrx.spectrum_measurement import GainSpan
        est = SpectrumEstimator(48000, 256)
        x = np.full(256, .1 + .1j)
        start = 900
        valid = [GainSpan(start, 256, 30., True)]
        invalid = [
            [],
            [GainSpan(start + 1, 255, 30., True)],
            [GainSpan(start, 255, 30., True)],
            [GainSpan(start, 257, 30., True)],
            [GainSpan(start, 128, 30., True), GainSpan(start + 127, 129, 20., True)],
            [GainSpan(start, 128, 30., True), GainSpan(start + 129, 127, 20., True)],
            [GainSpan(start, 256, 30., False)],
            [GainSpan(start, 256, float("nan"), True)],
        ]
        for spans in invalid:
            with self.subTest(spans=spans), self.assertRaises(ValueError):
                est.estimate_gain_corrected(x, start, spans, 30.)
        with self.assertRaises(ValueError):
            est.estimate_gain_corrected(x, start, valid, float("nan"))
        clipped = x.copy()
        clipped[7] = 1.0 + 0j
        with self.assertRaises(ValueError):
            est.estimate_gain_corrected(clipped, start, valid, 30.)

    def test_gain_blocks_sliced_to_fft_frame(self):
        from owrx.spectrum_measurement import GainSpan, slice_gain_spans
        blocks = [GainSpan(0, 100, 20., True), GainSpan(100, 100, 30., True),
                  GainSpan(200, 200, 40., True)]
        self.assertEqual(slice_gain_spans(blocks, 50, 256),
                         [GainSpan(50, 50, 20., True), GainSpan(100, 100, 30., True),
                          GainSpan(200, 106, 40., True)])
        with self.assertRaises(ValueError):
            slice_gain_spans(blocks[:2], 50, 256)
        with self.assertRaises(ValueError):
            slice_gain_spans([blocks[0], blocks[2]], 50, 256)
        with self.assertRaises(ValueError):
            slice_gain_spans([blocks[0], GainSpan(90, 310, 30., True)], 50, 256)


    def test_live_gain_metadata_vbw_and_recovery(self):
        from owrx.signal_stream import SignalDescriptor
        from owrx.spectrum_measurement import StreamingSpectrum, GainSpan
        from owrx.observation import parse_analysis
        reference = {"method": "sample_aligned_gain_reference", "reference_gain_db": 30.,
                     "offset_db": -25., "uncertainty_db": 1., "provenance": "synthetic"}
        desc = SignalDescriptor("iq", "cf32_le", 1024, 145000000, "fixture", rf_reference=reference)
        cfg = parse_analysis({"fft_size": 256, "fps": 4, "window": "hann", "vbw_hz": 1,
                              "include_bins": True})
        analyzer = StreamingSpectrum(desc, cfg)
        x = (.01*np.exp(2j*np.pi*8*np.arange(256)/256)).astype("<c8")
        frames = []
        # One gain change inside the FFT, with block boundaries independent
        # of the change and the next FFT frame.
        raw = x.copy()
        raw[90:] *= 10
        for lo, hi, gain in ((0, 90, 30.), (90, 256, 50.)):
            frames.extend(analyzer.push(raw[lo:hi].tobytes(), [GainSpan(lo, hi-lo, gain, True)]))
        frame = frames[0]
        self.assertTrue(frame["rf_estimate_valid"])
        self.assertAlmostEqual(frame["peak_dbm_estimate"], -65., places=5)
        self.assertAlmostEqual(frame["channel_power_dbm_estimate"], -65., places=5)
        self.assertAlmostEqual(frame["peak_rf_hz"], 145000032)
        self.assertEqual(len(frame["psd_dbm_hz_estimate"]), 256)
        self.assertGreater(abs(frame["peak_dbfs"] + 40.), 1.)
        frame = analyzer.push((x*10).tobytes(), [GainSpan(256, 256, 50., True)])[0]
        self.assertAlmostEqual(frame["channel_power_dbm_estimate"], -65., places=5)
        # Missing metadata invalidates only RF output and clears RF VBW.
        frame = analyzer.push((x*10).tobytes())[0]
        self.assertFalse(frame["rf_estimate_valid"])
        self.assertNotIn("psd_dbm_hz_estimate", frame)
        self.assertIn("psd_dbfs_hz", frame)
        frame = analyzer.push((x*2).tobytes(), [GainSpan(768, 256, 30., True)])[0]
        self.assertTrue(frame["rf_estimate_valid"])
        self.assertAlmostEqual(frame["channel_power_dbm_estimate"], -65.+20*np.log10(2.), places=5)
        frame = analyzer.push(x.tobytes(), [GainSpan(1024, 256, 30., False)])[0]
        self.assertFalse(frame["rf_estimate_valid"])


    def test_rf_frequency_response_applied_before_channel_integration(self):
        from owrx.signal_stream import SignalDescriptor
        from owrx.spectrum_measurement import StreamingSpectrum
        from owrx.observation import parse_analysis
        center, rate, n = 145000000, 1024, 256
        reference = {"offset_db": -30., "uncertainty_db": 1.,
                     "frequency_correction_db": [[center-512, -6.], [center+512, 6.]]}
        desc = SignalDescriptor("iq", "cf32_le", rate, center, "fixture", rf_reference=reference)
        cfg = parse_analysis({"fft_size": n, "fps": 4, "window": "rectangular", "include_bins": True})
        analyzer = StreamingSpectrum(desc, cfg)
        t = np.arange(n)
        x = (.1*np.exp(2j*np.pi*64*t/n)+.1*np.exp(-2j*np.pi*64*t/n)).astype("<c8")
        frame = analyzer.push(x.tobytes())[0]
        self.assertAlmostEqual(frame["peak_rf_hz"], center+256)
        self.assertAlmostEqual(frame["peak_dbm_estimate"], -47., places=5)
        expected = -50.+10*np.log10(10**.3+10**(-.3))
        self.assertAlmostEqual(frame["channel_power_dbm_estimate"], expected, places=5)
        self.assertAlmostEqual(frame["channel_power_dbfs"], 10*np.log10(.02), places=5)


    def test_end_to_end_measured_observation_replay(self):
        from owrx.gain_metadata import MeasuredIQBlock
        from owrx.signal_stream import SignalDescriptor
        from owrx.observation import CaptureRequest, ObservationManager
        from owrx.spectrum_measurement import GainSpan
        reference = {"method": "sample_aligned_gain_reference", "reference_gain_db": 30.,
                     "offset_db": -25., "uncertainty_db": 1., "provenance": "synthetic"}
        n, rate = 256, 1024
        tone = (.01*np.exp(2j*np.pi*8*np.arange(n)/n)).astype("<c8")
        class Adapter:
            index = 0
            def open(self, halt):
                return SignalDescriptor("iq", "cf32_le", rate, 145000000, "fixture", rf_reference=reference)
            def read(self):
                i = self.index
                self.index += 1
                raw = tone*(10 if i == 1 else 1)
                spans = (GainSpan(i*n, n, 50. if i == 1 else 30., True),) if i != 2 else ()
                return MeasuredIQBlock(raw.astype("<c8").tobytes(), i*n, 1, spans)
            def cancel(self):
                pass
            def close(self):
                pass
        request = CaptureRequest.parse({"source_id":"fixture","kind":"iq","duration":1,
            "max_bytes":8192,"analysis":{"fft_size":n,"fps":4,"vbw_hz":1,"include_bins":True},
            "stream_samples":False},8192)
        messages = []
        job = ObservationManager().start(request, Adapter(), send=messages.append)
        job.thread.join(5)
        self.assertFalse(job.thread.is_alive())
        self.assertEqual(job.status()["state"],"finished")
        frames = [m for m in messages if isinstance(m,dict) and m["type"]=="spectrum"]
        self.assertEqual([f["sample_start"] for f in frames],[0,256,512,768])
        self.assertEqual([f["rf_estimate_valid"] for f in frames],[True,True,False,True])
        for i in (0,1,3):
            self.assertAlmostEqual(frames[i]["channel_power_dbm_estimate"],-65.,places=5)
        self.assertNotIn("psd_dbm_hz_estimate",frames[2])
