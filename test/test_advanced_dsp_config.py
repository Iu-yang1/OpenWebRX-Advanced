import unittest
from owrx.advanced_dsp import DEFAULT_AUDIO, DEFAULT_IF, valid_audio, valid_if, audio_enabled, if_enabled


class TestAdvancedDspConfig(unittest.TestCase):
    def test_defaults_and_bounds(self):
        self.assertTrue(valid_audio(DEFAULT_AUDIO))
        self.assertTrue(valid_if(DEFAULT_IF))
        self.assertFalse(audio_enabled(DEFAULT_AUDIO))
        self.assertFalse(if_enabled(DEFAULT_IF))
        self.assertTrue(audio_enabled({**DEFAULT_AUDIO, "nr": "spectral"}))
        self.assertTrue(valid_audio({**DEFAULT_AUDIO, "nr": "deepfilternet"}))
        self.assertTrue(audio_enabled({**DEFAULT_AUDIO, "nr": "deepfilternet"}))
        self.assertTrue(if_enabled({**DEFAULT_IF, "notch": True}))
        self.assertTrue(if_enabled({**DEFAULT_IF, "iq_auto": True}))
        self.assertTrue(audio_enabled({**DEFAULT_AUDIO, "adaptive_anf": True}))
        self.assertFalse(valid_audio({**DEFAULT_AUDIO, "nr": "unknown"}))
        self.assertFalse(valid_audio({**DEFAULT_AUDIO, "strength": float("nan")}))
        self.assertFalse(valid_audio({**DEFAULT_AUDIO, "highpass": 3000, "lowpass": 300}))
        self.assertFalse(valid_audio({**DEFAULT_AUDIO, "leveler": 1}))
        self.assertFalse(valid_if({**DEFAULT_IF, "iq_phase_deg": 90}))
        self.assertFalse(valid_if({**DEFAULT_IF, "notch_width": 0}))
