import unittest
from owrx.interference_config import valid_interference_config


class TestInterferenceConfig(unittest.TestCase):
    def test_validation(self):
        config = {"nb": True, "threshold_db": 20, "auto": True, "frequencies": [1000, 1700], "width": 50}
        self.assertTrue(valid_interference_config(config))
        for invalid in ({"threshold_db": float("nan")}, {"width": 0}, {"frequencies": [float("inf")]}, {"nb": 1}, {"frequencies": "1000"}):
            self.assertFalse(valid_interference_config({**config, **invalid}))
