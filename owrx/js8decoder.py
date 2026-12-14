"""Executable selection and CLI contract for the JS8 audio chopper."""
import os
import re
import shutil
import subprocess
import tempfile


def js8_executable():
    return shutil.which("owrx-js8") or shutil.which("js8") or "js8"


def js8_available():
    env = os.environ.copy()
    env.pop("DISPLAY", None)
    env.pop("WAYLAND_DISPLAY", None)
    try:
        with tempfile.TemporaryDirectory(prefix="owrx-js8-check-") as directory:
            result = subprocess.run([js8_executable(), "--help"],
                                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, text=True, errors="replace",
                                    cwd=directory, env=env, timeout=5)
        return result.returncode == 0 and all(
            re.search(r"(?<![\w-])" + option + r"(?![\w-])", result.stdout)
            for option in ("--js8", "--sub-mode", "--depth"))
    except (OSError, subprocess.TimeoutExpired):
        return False
