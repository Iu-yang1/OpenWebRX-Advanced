import subprocess
import unittest
from unittest.mock import patch
from owrx.feature import FeatureDetector

class TestAcarsFeature(unittest.TestCase):
    @patch("owrx.feature.subprocess.run")
    def test_banner_after_diagnostics(self, run):
        run.return_value = subprocess.CompletedProcess([], 1,
            "lib diagnostic\nother line\nmore\nextra\nAcarsdec v4.2 Copyright (c) 2025\n")
        self.assertTrue(FeatureDetector().has_acarsdec())
        self.assertEqual(run.call_args.kwargs["timeout"], 3)
        self.assertEqual(run.call_args.kwargs["stderr"], subprocess.STDOUT)
        for banner in ("Acarsdec 3.9 Copyright (c)", "not an ACARS decoder"):
            run.return_value = subprocess.CompletedProcess([], 1, banner)
            self.assertFalse(FeatureDetector().has_acarsdec())
        run.return_value = subprocess.CompletedProcess([], -11, "Acarsdec 4.2 Copyright")
        self.assertFalse(FeatureDetector().has_acarsdec())
        run.side_effect = subprocess.TimeoutExpired("acarsdec", 3)
        self.assertFalse(FeatureDetector().has_acarsdec())
