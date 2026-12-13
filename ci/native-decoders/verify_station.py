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
        if result.returncode or len(fields) != 2 or fields[0] != "ii" or subprocess.run(
                ["dpkg", "--compare-versions", fields[1], "ge", info["version"]]).returncode:
            errors.append(name)
        else:
            print(name, fields[1], "installed", flush=True)
    if errors:
        raise SystemExit(f"Missing/misconfigured packages: {errors}")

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
            env={k: v for k, v in {**os.environ, "HOME": home}.items() if k != "DISPLAY"},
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
        unresolved = [r for r in missing if not (feature == "digital_voice_digiham" and r == "codecserver_ambe")]
        if unresolved:
            failures[feature] = unresolved
    print("Known packaging/external gaps:", manifest["pending"], manifest["external_requirements"])
    if failures:
        raise SystemExit(f"Runtime verification failed: {failures}")
    if not manifest["complete"]:
        print("Candidate only: not all decoder packages are available.")

if __name__ == "__main__":
    manifest = json.loads(Path(sys.argv[1]).read_text())
    verify_packages(manifest)
    verify_features(manifest)
