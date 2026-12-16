import json
import tempfile
import unittest
from pathlib import Path

from owrx.power_calibration import airspy_gain_status, load_airspy_reference


class AirspyReferenceTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "reference.json"
        self.state = airspy_gain_status("airspy", {
            "supported": True, "driver": "Airspy", "hardware": "Airspy", "serial": "00ab",
            "agc": False, "frequency": 145000000, "sample_rate_hz": 2500000,
            "antenna": "RX", "channel": 0, "bandwidth_hz": 0,
            "frontend_settings": {"biastee": "false", "bitpack": "false"},
            "gains": {k: {"value": v} for k, v in {"LNA": 8, "MIX": 5, "VGA": 10}.items()},
        })
        self.record = {
            "driver": "airspy", "hardware": "Airspy R2", "serial": "ab",
            "source_id": "airspy", "profile_id": "vhf", "sample_rate": 2500000,
            "frequency_min_hz": 140000000, "frequency_max_hz": 150000000,
            "normalization": "connector_cf32_complex_magnitude",
            "frontend": {"antenna": "RX", "channel": 0, "bandwidth_hz": 0,
                         "settings": {"biastee": "false", "bitpack": "false"}},
            "fixed_gain_state": {"LNA": 8, "MIX": 5, "VGA": 10},
            "full_scale_reference_dbm": -24, "external_gain_db": 2, "uncertainty_db": 1,
            "provenance": "synthetic fixture only",
        }
        self.write([self.record])

    def write(self, records):
        self.path.write_text(json.dumps(records), encoding="utf-8")

    def select(self, state=None, serial="ab", profile="vhf"):
        return load_airspy_reference(self.path, "airspy", profile, 2500000,
                                     self.state if state is None else state, serial)

    def test_exact_state_reference(self):
        self.assertEqual(self.select()["offset_db"], -26)
        self.assertIsNone(self.select()["gain_db"])
        self.assertEqual(self.state["gain_semantics"], "stage_indices")
        self.assertFalse(self.state["sample_aligned_gain"])

    def test_mismatch_and_ambiguity(self):
        for change in (
            {"serial": "ac"}, {"agc": True}, {"agc": None}, {"frequency": 149000000},
            {"sample_rate_hz": 3000000}, {"frontend_settings": {}},
            {"frontend_settings": {"biastee": "true", "bitpack": "false"}},
            {"gains": {"LNA": {"value": 8}, "MIX": {"value": 5}, "VGA": {"value": 11}}},
            {"antenna": "other"}, {"supported": False},
        ):
            with self.subTest(change=change):
                self.assertIsNone(self.select({**self.state, **change}))
        self.assertIsNone(self.select(serial=""))
        self.assertIsNone(self.select(profile="other"))
        self.write([self.record, self.record])
        self.assertIsNone(self.select())

    def test_hf_digital_agc_is_not_fixed_gain(self):
        state = airspy_gain_status("airspyhf", {**self.state, "driver": "AirspyHF", "hardware": "AirspyHF"})
        self.assertEqual(state["internal_digital_agc"], "not_observable")
        self.assertEqual(state["gain_semantics"], "nominal_hf_attenuation_lna")
        self.assertIsNone(self.select(state))
        self.assertFalse(airspy_gain_status("airspy", state)["supported"])


    def test_frequency_dependent_reference_coverage(self):
        knots = [[143000000, -2.], [145000000, 0.], [147000000, 2.]]
        self.write([{**self.record, "frequency_correction_db": knots}])
        self.assertEqual(self.select()["frequency_correction_db"], knots)
        for bad in (knots[:2], knots[::-1], [knots[0], knots[0], knots[2]]):
            self.write([{**self.record, "frequency_correction_db": bad}])
            with self.assertRaises(ValueError):
                self.select()


    def test_runtime_gain_uses_driver_advertised_ranges(self):
        from owrx.power_calibration import encode_airspy_runtime_gain
        state = {**self.state, "agc_supported": True, "gains": {
            name: {"value": 5, "min": 0, "max": 15, "step": 1}
            for name in ("LNA", "MIX", "VGA")}}
        self.assertEqual(encode_airspy_runtime_gain(state, {"LNA": 3, "MIX": 4, "VGA": 5}), "LNA=3,MIX=4,VGA=5")
        self.assertEqual(encode_airspy_runtime_gain(state, "auto"), "auto")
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
