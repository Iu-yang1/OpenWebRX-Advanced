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


    def test_recovery_preserves_original_timestamp_and_pcm(self):
        import tempfile
        import wave
        from pathlib import Path
        from owrx.js8decoder import decode_js8, split_timing_recovery

        with tempfile.TemporaryDirectory() as directory:
            audio = Path(directory) / "261214_000000.wav"
            samples = b"\x01\x02" * 180000
            with wave.open(str(audio), "wb") as wav:
                wav.setparams((1, 2, 12000, 0, "NONE", "not compressed"))
                wav.writeframes(samples)
            message = b"123456 " + b"x" * 48

            def decoder(path, mode, depth, cwd):
                with wave.open(str(path), "rb") as wav:
                    data = wav.readframes(wav.getnframes())
                self.assertEqual(path.name, audio.name)
                self.assertEqual(len(data), len(samples))
                if path == audio:
                    self.assertEqual(data, samples)
                    return []
                self.assertEqual(data[:18000], bytes(18000))
                self.assertEqual(data[18000:], samples[:-18000])
                return [message]

            with patch("owrx.js8decoder._run_decoder", side_effect=decoder) as run:
                lines = decode_js8(audio, "A", 3, directory)
                self.assertEqual(run.call_count, 2)
                self.assertEqual([split_timing_recovery(line) for line in lines], [(message, .75)])
            with patch("owrx.js8decoder._run_decoder", return_value=[message]) as run:
                self.assertEqual(decode_js8(audio, "A", 3, directory), [message])
                self.assertEqual(run.call_count, 1)
            with patch("owrx.js8decoder._run_decoder", return_value=[]) as run:
                self.assertEqual(decode_js8(audio, "E", 3, directory), [])
                self.assertEqual(run.call_count, 1)
            self.assertEqual(list(Path(directory).iterdir()), [audio])
