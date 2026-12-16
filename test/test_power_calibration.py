import unittest
from owrx.power_calibration import CalibrationKey, PowerCalibration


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
