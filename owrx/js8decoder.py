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


# Internal marker for a recovered frame, stripped before JS8Py parsing.
RECOVERY_PREFIX = b"<TimingRecovery> "
RECOVERY_SHIFT = .75


def split_timing_recovery(line):
    if line.startswith(RECOVERY_PREFIX):
        return line[len(RECOVERY_PREFIX):], RECOVERY_SHIFT
    return line, 0.0


def _run_decoder(audio, mode, depth, directory):
    env = os.environ.copy()
    env.pop("DISPLAY", None)
    env.pop("WAYLAND_DISPLAY", None)
    env.setdefault("OMP_NUM_THREADS", "2")
    result = subprocess.run(
        ["nice", "-n", "10", js8_executable(), "-8", "-b", mode, "-d", str(depth),
         "-L", "0", "-H", "5000", str(audio)],
        cwd=directory, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
        timeout=120, check=True)
    counts = re.findall(rb"<DecodeFinished>\s+(\d+)", result.stdout)
    if not counts:
        raise RuntimeError("JS8 decoder did not emit completion marker")
    frames = [line for line in result.stdout.splitlines() if len(line) >= 46 and line[:6].isdigit()]
    if len(frames) != int(counts[-1]):
        raise RuntimeError("JS8 decoder frame/count mismatch")
    return frames


def decode_js8(file, mode, depth, temporary_directory=None):
    """Decode the original window, retry once on an empty JS8-A result."""
    from pathlib import Path
    import wave

    audio = Path(file).resolve()
    with tempfile.TemporaryDirectory(prefix="owrx-js8-", dir=temporary_directory) as directory:
        root = Path(directory)
        original = _run_decoder(audio, mode, depth, root)
        if original or mode != "A":
            return original
        with wave.open(str(audio), "rb") as wav:
            params = wav.getparams()
            if (params.nchannels, params.sampwidth, params.framerate, params.comptype) != (1, 2, 12000, "NONE"):
                raise ValueError("JS8 recovery expects 12 kHz signed 16-bit mono PCM")
            samples = wav.readframes(params.nframes)
        shift_bytes = int(params.framerate * RECOVERY_SHIFT) * params.sampwidth
        if len(samples) <= shift_bytes:
            return original
        retry = root / "retry"
        retry.mkdir()
        candidate = retry / audio.name
        with wave.open(str(candidate), "wb") as wav:
            wav.setparams(params)
            wav.writeframes(bytes(shift_bytes) + samples[:-shift_bytes])
        return [RECOVERY_PREFIX + line for line in _run_decoder(candidate, mode, depth, retry)]
