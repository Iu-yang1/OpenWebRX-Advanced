import subprocess
import unittest
from unittest.mock import patch

from owrx.feature import FeatureDetector


class TestDreamFeature(unittest.TestCase):
    @patch("owrx.feature.CoreConfig")
    @patch("owrx.feature.subprocess.run")
    def test_headless_cli(self, run, config):
        config.return_value.get_temporary_directory.return_value = "/tmp"
        run.return_value = subprocess.CompletedProcess([], 0, "--sigsrate --audsrate --snddevin --snddevout --status-socket")
        self.assertTrue(FeatureDetector().has_dream())
        self.assertTrue(FeatureDetector().has_dream_2_2())
        self.assertEqual(run.call_args.kwargs["stderr"], subprocess.STDOUT)
        run.return_value = subprocess.CompletedProcess([], 0, "GUI-only Dream")
        self.assertFalse(FeatureDetector().has_dream())
        run.side_effect = FileNotFoundError("dream")
        self.assertFalse(FeatureDetector().has_dream())
