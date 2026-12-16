import unittest

from owrx.hardware_gain import rsp1_gain_reduction


class HardwareGainTest(unittest.TestCase):
    def test_rsp1_nominal_gain_table(self):
        for frequency, expected in ((14e6, 64), (432e6, 47), (1296e6, 45)):
            self.assertEqual(rsp1_gain_reduction(frequency, 1, 40), expected)
        self.assertEqual(rsp1_gain_reduction(14e6, 2.0, 40), 59)
        self.assertEqual(rsp1_gain_reduction(420e6, 3, 40), 66)
        with self.assertRaises(ValueError):
            rsp1_gain_reduction(14e6, 4, 40)
