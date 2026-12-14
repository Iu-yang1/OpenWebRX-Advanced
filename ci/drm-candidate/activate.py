#!/usr/bin/env python3
"""Install a locally compiled and tested Rafael Dream without touching distro DEBs."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path("/opt/openwebrx-drm/rafael")
DROPIN = Path("/etc/systemd/system/openwebrx.service.d/91-drm-rafael.conf")
PREVIOUS = ROOT / "activation-previous.json"
CORE = "6a1380ac94eaae68fbb40db5e3c2d8f8eca116a6"
ADAPTER = "fddf0cc69d0085d864d35e43e761de76104cfb17"
FIXTURE = "fca55623c35d25de97c348d294b7efeeb2c961b1b630efc0107237fa00b90269"

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def verify(work, report):
    binary = work / "build/dream"
    build = json.loads((work / "build-report.json").read_text())
    acceptance = json.loads((report / "acceptance.json").read_text())
    sha = digest(binary)
    if (build["core"], build["adapter"], build["binary_sha256"],
        build["linked_fdk"], build["upstream_xhe_tests"]) != (CORE, ADAPTER, sha, "vendored static", "passed"):
        raise ValueError("Build report does not identify the pinned tested binary")
    if acceptance.get("binary_sha256") != sha:
        raise ValueError("Run current acceptance.py against this binary first")
    replay = acceptance["real_xhe_replay"]
    pipe = acceptance["pipe"]
    if (acceptance["fixture_sha256"] != FIXTURE or not replay["xhe_services"]
        or replay["status_errors"] or replay["audible_seconds"] < 5
        or pipe["bytes"] < 384000 or pipe["status_messages"] < 2):
        raise ValueError("Candidate replay/pipe acceptance did not pass")
    return binary, sha

def atomic_write(path, data, mode):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix="."+path.name+".", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(name, mode)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)

def restart():
    for command in (["systemctl","daemon-reload"], ["systemctl","restart","openwebrx"],
                    ["systemctl","is-active","--quiet","openwebrx"]):
        subprocess.run(command, check=True)

def restore(content):
    if content is None:
        DROPIN.unlink(missing_ok=True)
    else:
        atomic_write(DROPIN, content, 0o644)

def activate(binary, sha):
    linkage = subprocess.run(["ldd", binary], text=True, stdout=subprocess.PIPE, check=True).stdout
    if "not found" in linkage or "libfdk-aac.so" in linkage:
        raise ValueError("Unexpected dynamic linkage: "+linkage)
    target = ROOT / sha[:16] / "bin/dream"
    if not target.exists():
        atomic_write(target, binary.read_bytes(), 0o755)
    elif digest(target) != sha:
        raise ValueError("Existing candidate binary differs from its digest")
    config = ('[Service]\nEnvironment="PATH='+str(target.parent)
              +':/opt/openwebrx-drm/rafael/bin:/opt/openwebrx-drm/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"\n').encode()
    old = DROPIN.read_bytes() if DROPIN.exists() else None
    if old == config:
        print("Candidate already selected:", target)
        return
    saved = PREVIOUS.read_bytes() if PREVIOUS.exists() else None
    atomic_write(PREVIOUS, json.dumps({"dropin": None if old is None else base64.b64encode(old).decode(),
        "installed": str(target)}).encode()+b"\n", 0o600)
    try:
        atomic_write(DROPIN, config, 0o644)
        restart()
    except Exception:
        restore(old)
        if saved is None:
            PREVIOUS.unlink(missing_ok=True)
        else:
            atomic_write(PREVIOUS, saved, 0o600)
        restart()
        raise
    print("Candidate selected:", target, "(live reception still needs testing)")

def rollback():
    saved = json.loads(PREVIOUS.read_text())
    old = saved["dropin"]
    current = DROPIN.read_bytes() if DROPIN.exists() else None
    restore(None if old is None else base64.b64decode(old))
    try:
        restart()
    except Exception:
        restore(current)
        restart()
        raise
    PREVIOUS.unlink()
    print("Previous Dream search path restored")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("verify","activate","rollback"))
    parser.add_argument("work", type=Path, nargs="?")
    parser.add_argument("report", type=Path, nargs="?")
    args = parser.parse_args()
    if args.action != "verify" and os.geteuid() != 0:
        parser.error("activation and rollback require root")
    if args.action == "rollback":
        rollback()
        return
    if args.work is None or args.report is None:
        parser.error("work and report are required")
    binary, sha = verify(args.work.resolve(), args.report.resolve())
    print("Verified locally built candidate:", sha)
    if args.action == "activate":
        activate(binary, sha)

if __name__ == "__main__":
    main()
