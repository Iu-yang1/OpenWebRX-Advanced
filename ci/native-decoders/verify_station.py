"""Verify installation and all registered decoder requirements as the service user."""
import json
import os
from pathlib import Path
import pwd
import subprocess
import sys
import tempfile

def verify_packages(manifest):
    errors = []
    for name, info in manifest["packages"].items():
        result = subprocess.run(["dpkg-query", "-W", "-f=${db:Status-Abbrev} ${Version}", name],
                                capture_output=True, text=True)
        fields = result.stdout.split()
        comparison = "eq" if name in ("satdump", "satdump-data") else "ge"
        if result.returncode or len(fields) != 2 or fields[0] not in ("ii", "hi") or subprocess.run(
                ["dpkg", "--compare-versions", fields[1], comparison, info["version"]]).returncode:
            errors.append(name)
        else:
            print(name, fields[1], "installed", flush=True)
    if errors:
        raise SystemExit(f"Missing/misconfigured packages: {errors}")

def service_environment():
    """Use the live service's decoder search path, not the invoking root shell."""
    env = os.environ.copy()
    pid = subprocess.check_output(
        ["systemctl", "show", "openwebrx", "--property=MainPID", "--value"],
        text=True, timeout=10).strip()
    if not pid.isdecimal() or int(pid) <= 0:
        raise RuntimeError("OpenWebRX has no running service process")
    entries = Path("/proc", pid, "environ").read_bytes().split(b"\0")
    for key in ("PATH", "LD_LIBRARY_PATH"):
        env.pop(key, None)
        prefix = os.fsencode(key + "=")
        for entry in entries:
            if entry.startswith(prefix):
                env[key] = os.fsdecode(entry[len(prefix):])
                break
    return env


def verify_features(manifest):
    features = list(manifest["features"])
    code = """
import json, sys
from owrx.config.core import CoreConfig
CoreConfig.load()
from owrx.feature import FeatureDetector
f = FeatureDetector()
report = {}
for name in json.loads(sys.argv[1]):
    missing = []
    for r in f.get_requirements(name):
        try:
            if not f.has_requirement(r):
                missing.append(r)
        except Exception as exc:
            missing.append(r + ": " + repr(exc))
    report[name] = missing
print(json.dumps(report))
"""
    user = pwd.getpwnam("openwebrx")
    with tempfile.TemporaryDirectory(prefix="owrx-verify-") as home:
        os.chown(home, user.pw_uid, user.pw_gid)
        result = subprocess.run(["setpriv", f"--reuid={user.pw_uid}", f"--regid={user.pw_gid}",
            "--init-groups", "/usr/bin/python3", "-c", code, json.dumps(features)],
            env={k: v for k, v in {**service_environment(), "HOME": home}.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")},
            cwd=home, capture_output=True, text=True, timeout=600, start_new_session=True)
        print(result.stderr, end="")
        if result.returncode:
            raise SystemExit(result.returncode)
        report = json.loads(result.stdout.strip().splitlines()[-1])
    failures = {}
    for feature, missing in report.items():
        print(feature, "OK" if not missing else "MISSING: " + ", ".join(missing))
        group = manifest["features"][feature]
        if "pending" in group.split("+") or group == "external":
            continue
        if missing:
            failures[feature] = missing
    print("Known packaging/external gaps:", manifest["pending"], manifest["external_requirements"])
    if failures:
        raise SystemExit(f"Runtime verification failed: {failures}")
    if not manifest["complete"]:
        print("Candidate only: not all decoder packages are available.")

if __name__ == "__main__":
    manifest = json.loads(Path(sys.argv[1]).read_text())
    verify_packages(manifest)
    verify_features(manifest)
    if "openwebrx-dsp-native" in manifest["packages"]:
        subprocess.run(["/usr/bin/python3", "-c",
            "from csdr.module.neural_nr import available; from csdr.module.native_dsp import backend; assert available(); assert backend() != 'numpy'; print('Native DSP:', backend(), 'RNNoise OK')"], check=True)
    if "openwebrx-deepfilternet" in manifest["packages"]:
        user = pwd.getpwnam("openwebrx")
        code = ("import numpy as np; from csdr.module.deepfilter_nr import DeepFilterNR; "
                "nr=DeepFilterNR(12000); y=nr.process(np.full(1200,.01,np.float32),1.); "
                "assert nr.active and nr.frames == 10 and np.isfinite(y).all(), nr.error; "
                "print('DeepFilterNet3 inference OK:',nr.delay_ms,'ms')")
        subprocess.run(["setpriv", f"--reuid={user.pw_uid}", f"--regid={user.pw_gid}",
                        "--init-groups", "/usr/bin/python3", "-c", code],
                       env=service_environment(), cwd="/tmp", timeout=120, check=True)
