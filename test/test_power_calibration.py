import unittest
import json
import tempfile
from pathlib import Path
from owrx.power_calibration import CalibrationKey, PowerCalibration, rsp1_gain_reduction, input_referred_dbm


class CalibrationTest(unittest.TestCase):
    def test_known_linear_response(self):
        key = CalibrationKey("rsp1", "hf", 14074000, 2000000, "fixed-gain-A")
        c = PowerCalibration.fit(key, [(-70,-110),(-50,-90),(-30,-70)], 0.2)
        self.assertAlmostEqual(c.convert(key,-45),-85)
        self.assertAlmostEqual(c.uncertainty_db,0.2)
        with self.assertRaises(ValueError):
            c.convert(key,-80)
        with self.assertRaises(ValueError):
            c.convert(CalibrationKey("rsp1","hf",14075000,2000000,"fixed-gain-A"),-45)

    def test_nonlinear_response_rejected(self):
        key = CalibrationKey("rsp1","hf",14074000,2000000,"fixed-gain-A")
        with self.assertRaises(ValueError):
            PowerCalibration.fit(key,[(-70,-110),(-50,-90),(-30,-80)],0.2)

    def test_rsp1_nominal_gain_table(self):
        for frequency, expected in ((14e6, 64), (432e6, 47), (1296e6, 45)):
            self.assertEqual(rsp1_gain_reduction(frequency, 1, 40), expected)
        self.assertEqual(rsp1_gain_reduction(14e6, 2.0, 40), 59)
        self.assertEqual(rsp1_gain_reduction(420e6, 3, 40), 66)
        with self.assertRaises(ValueError):
            rsp1_gain_reduction(14e6, 4, 40)

    def test_gain_transfer_preserves_input_power(self):
        self.assertEqual(input_referred_dbm(-40, -30, 50, 50), -70)
        self.assertEqual(input_referred_dbm(-60, -30, 50, 30), -70)
        self.assertEqual(input_referred_dbm(-40, -30, 50, 50, 10), -80)
        with self.assertRaises(ValueError):
            input_referred_dbm(-40, float("nan"), 50, 50)


    def test_rsp1_vendor_reference(self):
        from owrx.power_calibration import load_rsp1_reference
        state = {"supported":True,"hardware":"RSP1","agc":False,"frequency":14074000,"driver_current_gain_db":30}
        record = {"hardware":"RSP1","source_id":"rsp","profile_id":"hf","sample_rate":2000000,
                  "frequency_min_hz":14000000,"frequency_max_hz":14350000,"full_scale_reference_dbm":-20,
                  "reference_gain_db":40,"external_gain_db":3,"uncertainty_db":1,
                  "normalization":"connector_cf32_complex_magnitude","provenance":"synthetic fixture"}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"reference.json"
            path.write_text(json.dumps([record]),encoding="utf-8")
            ref = load_rsp1_reference(path,"rsp","hf",2000000,state)
            self.assertEqual(ref["offset_db"],-13)
            self.assertIsNone(load_rsp1_reference(path,"rsp","hf",1000000,state))
            self.assertIsNone(load_rsp1_reference(path,"rsp","hf",2000000,{**state,"agc":True}))
            self.assertIsNone(load_rsp1_reference(path,"rsp","hf",2000000,{**state,"hardware":"RSP1A"}))
