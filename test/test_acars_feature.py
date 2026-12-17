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

    @patch("owrx.feature.subprocess.run")
    def test_git_banner_requires_raw_float_and_json_file_capabilities(self, run):
        sound = "sndfile input accepts as parameter:\n'subtype=', 'channels=', 'endian='\n32-bit cpu-endian float data"
        output = 'Supported FORMAT:\n "json": JSON\nSupported DESTINATION:\n "file": file output\n'
        for version in ("dfd62e2-dirty", "a1b2c3d", "1234567-dirty"):
            banner = "Missing input\nAcarsdec " + version + " Copyright (c)\n"
            run.side_effect = [subprocess.CompletedProcess([], 1, text) for text in (banner, sound, output)]
            self.assertTrue(FeatureDetector().has_acarsdec())
            self.assertEqual(run.call_args_list[-2].args[0], ["acarsdec", "--sndfile", "help"])
            self.assertEqual(run.call_args_list[-1].args[0], ["acarsdec", "--output", "help"])
            for bad_sound, bad_output in ((sound, 'Supported FORMAT:\n "text": text\nSupported DESTINATION:\n "file": file'), ("no raw input", output)):
                run.side_effect = [subprocess.CompletedProcess([], 1, text) for text in (banner, bad_sound, bad_output)]
                self.assertFalse(FeatureDetector().has_acarsdec())
            run.side_effect = [subprocess.CompletedProcess([], 1, banner), subprocess.CompletedProcess([], -11, sound), subprocess.CompletedProcess([], 1, output)]
            self.assertFalse(FeatureDetector().has_acarsdec())
            run.side_effect = [subprocess.CompletedProcess([], 1, banner), subprocess.TimeoutExpired("acarsdec", 3)]
            self.assertFalse(FeatureDetector().has_acarsdec())
