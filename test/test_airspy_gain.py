import unittest

from owrx.hardware_gain import airspy_gain_status, encode_airspy_runtime_gain, airspy_preset


class AirspyGainTest(unittest.TestCase):
    def setUp(self):
        self.state = airspy_gain_status("airspy", {
            "supported": True, "driver": "Airspy", "hardware": "Airspy",
            "agc": False, "gains": {name: {"value": 5} for name in ("LNA","MIX","VGA")},
        })

    def test_driver_identity_and_gain_semantics(self):
        self.assertEqual(self.state["gain_semantics"], "stage_indices")
        self.assertFalse(self.state["sample_aligned_gain"])
        hf = airspy_gain_status("airspyhf", {**self.state, "driver": "AirspyHF", "hardware": "AirspyHF"})
        self.assertEqual(hf["internal_digital_agc"], "not_observable")
        self.assertEqual(hf["gain_semantics"], "nominal_hf_attenuation_lna")
        self.assertFalse(airspy_gain_status("airspy", hf)["supported"])

    def test_runtime_gain_uses_driver_advertised_ranges(self):
        state = {**self.state, "agc_supported": True, "gains": {
            name: {"value": 5, "min": 0, "max": 15, "step": 1}
            for name in ("LNA", "MIX", "VGA")}}
        self.assertEqual(encode_airspy_runtime_gain(state, {"LNA": 3, "MIX": 4, "VGA": 5}), "LNA=3,MIX=4,VGA=5")
        self.assertEqual(encode_airspy_runtime_gain(state, "auto"), "auto")
        with self.assertRaises(ValueError):
            encode_airspy_runtime_gain(state, "hardware")
        self.assertEqual(encode_airspy_runtime_gain({**state, "auto_level":14}, "hardware"), "HWAGC=1")
        for value in ({"LNA": 3, "MIX": 4}, {"LNA": 16, "MIX": 4, "VGA": 5},
                      {"LNA": 3.5, "MIX": 4, "VGA": 5}, {"LNA": True, "MIX": 4, "VGA": 5}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                encode_airspy_runtime_gain(state, value)
        hf = {**state, "gain_family": "airspyhf", "gains": {
            "LNA": {"min": 0, "max": 6, "step": 6},
            "RF": {"min": -48, "max": 0, "step": 6}}}
        self.assertEqual(encode_airspy_runtime_gain(hf, {"LNA": 6, "RF": -18}), "LNA=6,RF=-18")
        with self.assertRaises(ValueError):
            encode_airspy_runtime_gain(hf, {"LNA": 6, "RF": -17})
        with self.assertRaises(ValueError):
            encode_airspy_runtime_gain({**hf, "gains": {}}, "auto")

    def test_official_presets(self):
        self.assertEqual(airspy_preset("linearity", 0), {"LNA":0,"MIX":0,"VGA":4})
        self.assertEqual(airspy_preset("linearity", 21), {"LNA":14,"MIX":12,"VGA":13})
        self.assertEqual(airspy_preset("sensitivity", 21), {"LNA":14,"MIX":12,"VGA":13})
        for mode in ("linearity", "sensitivity"):
            for level in range(22):
                self.assertTrue(all(0 <= v <= 15 for v in airspy_preset(mode, level).values()))
        for level in (-1,22,True,1.5):
            with self.assertRaises(ValueError):
                airspy_preset("linearity", level)
