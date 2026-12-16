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
