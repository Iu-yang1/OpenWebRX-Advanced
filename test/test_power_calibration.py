import unittest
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
