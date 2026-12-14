import subprocess
import unittest
from unittest.mock import patch

from owrx.feature import FeatureDetector
from owrx.js8decoder import js8_executable


class TestJs8Decoder(unittest.TestCase):
    @patch("owrx.js8decoder.shutil.which")
    def test_selection(self, which):
        which.side_effect = lambda name: "/usr/bin/" + name
        self.assertEqual(js8_executable(), "/usr/bin/owrx-js8")
        which.side_effect = lambda name: "/usr/bin/js8" if name == "js8" else None
        self.assertEqual(js8_executable(), "/usr/bin/js8")
        which.side_effect = None
        which.return_value = None
        self.assertEqual(js8_executable(), "js8")

    @patch("owrx.js8decoder.subprocess.run")
    @patch("owrx.js8decoder.js8_executable", return_value="/usr/bin/owrx-js8")
    def test_cli_contract(self, executable, run):
        run.return_value = subprocess.CompletedProcess([], 0,
            "Usage: js8 [OPTIONS] file1\n -8, --js8\n -b, --sub-mode A\n -d, --depth DEPTH\n")
        self.assertTrue(FeatureDetector().has_js8())
        self.assertEqual(run.call_args.args[0], ["/usr/bin/owrx-js8", "--help"])
        self.assertEqual(run.call_args.kwargs["timeout"], 5)
        for output in ("JS8Call GUI", "--js8 --sub-mode", "--js8call --sub-mode --depth"):
            run.return_value = subprocess.CompletedProcess([], 0, output)
            self.assertFalse(FeatureDetector().has_js8())
        run.return_value = subprocess.CompletedProcess([], -11, "--js8 --sub-mode --depth")
        self.assertFalse(FeatureDetector().has_js8())
        run.side_effect = subprocess.TimeoutExpired("js8", 5)
        self.assertFalse(FeatureDetector().has_js8())
        run.side_effect = FileNotFoundError()
        self.assertFalse(FeatureDetector().has_js8())
