#!/usr/bin/env python3
"""Build pinned decoder packages in a disposable Resolute container."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time

from compat import port_dump978

ROOT = Path(__file__).resolve().parents[2]
LOCK = json.loads((ROOT / "ci/native-decoders/sources.json").read_text())
WORK = ROOT / "native-build"
DIST = ROOT / "native-dist"
ENV = {**os.environ, "DEBIAN_FRONTEND": "noninteractive",
       "DEB_BUILD_OPTIONS": "parallel=2", "CMAKE_POLICY_VERSION_MINIMUM": "3.5"}


def run(*args, cwd=None, capture=False):
    print("+", *args, flush=True)
    return subprocess.run(args, cwd=cwd, env=ENV, check=True, text=True,
                          stdout=subprocess.PIPE if capture else None).stdout


def validate_target():
    if os.geteuid() != 0:
        raise SystemExit("Run inside the root CI container, not on the station.")
    release = dict(line.strip().split("=", 1) for line in Path("/etc/os-release").read_text().splitlines() if "=" in line)
    assert release["ID"].strip('"') == "ubuntu"
    assert release["VERSION_ID"].strip('"') == LOCK["target"]["version"]
    assert run("dpkg", "--print-architecture", capture=True).strip() == LOCK["target"]["architecture"]
    assert f"{sys.version_info.major}.{sys.version_info.minor}" == LOCK["target"]["python"]


def checkout(spec):
    name, repo, sha = spec
    parent = WORK / name
    parent.mkdir(parents=True, exist_ok=False)
    source = parent / "source"
    run("git", "init", str(source))
    run("git", "remote", "add", "origin", "https://github.com/" + repo + ".git", cwd=source)
    run("git", "fetch", "--depth=1", "origin", sha, cwd=source)
    run("git", "checkout", "--detach", "FETCH_HEAD", cwd=source)
    assert run("git", "rev-parse", "HEAD", cwd=source, capture=True).strip() == sha
    run("git", "submodule", "update", "--init", "--recursive", cwd=source)
    return parent, source


def adapt(name, source, core):
    control = source / "debian/control"
    if not control.is_file():
        raise RuntimeError(f"{name}: upstream Debian recipe missing")
    data = control.read_text()
    if name == "dream":
        # A live stdin device must never be opened by file-format probes.
        # SetInputDevice("-") still reaches FileTyper through SetSoundInterface.
        typer = source / "src/util/FileTyper.cpp"
        original = typer.read_text()
        anchor = "FileTyper::type FileTyper::resolve(const string& str)\n{\n"
        assert original.count(anchor) == 1, "Dream FileTyper source changed"
        typer.write_text(original.replace(anchor, anchor +
            "    // stdin is a live sound device, not a file to probe.\n"
            "    if (str == \"-\") return unrecognised;\n"))
        data = data.replace("qt5-default", "qt5-qmake, qtbase5-dev")
        data = data.replace("libfdk-aac-dev", "libfdk-aac-dev, libspeex-dev, libpulse-dev, libsamplerate0-dev, libfaad-dev, libsndfile1-dev")
        rules = source / "debian/rules"
        rules.write_text("#!/usr/bin/make -f\n%:\n\tdh $@\n\noverride_dh_auto_configure:\n\tqmake PREFIX=/usr CONFIG+=console CONFIG+=fdk-aac dream.pro\n")
    # Exact CSDR versions are built as ABI fixtures, never published in decoder groups.
    if name in ("csdr", "pycsdr"):
        version = run("dpkg-parsechangelog", "-SVersion", cwd=source, capture=True).strip()
        assert version == LOCK["target"]["csdr"], (name, version)
    if name == "csdr":
        data = data.replace("Build-Depends:", "Build-Depends: cmake, pkg-config,")
    if name in ("dumpvdl2", "dumphfdl"):
        data = data.replace("Build-Depends:", "Build-Depends: libglib2.0-dev,")
    if name == "dump978":
        port_dump978(source)
        data = data.replace("libboost-system-dev, ", "")
    control.write_text(data)
    compat = source / "debian/compat"
    if compat.is_file() and int(compat.read_text().strip()) < 10:
        compat.write_text("10\n")
    if not core:
        version = run("dpkg-parsechangelog", "-SVersion", cwd=source, capture=True).strip()
        run("dch", "--newversion", version + {"dream": "+advanced.resolute2", "dump978": "+advanced.resolute3", "dumpvdl2": "+advanced.resolute2", "dumphfdl": "+advanced.resolute2"}.get(name, "+advanced.resolute1"), "--distribution", "resolute",
            "Rebuild pinned upstream source for Ubuntu 26.04 / OpenWebRX-Advanced.", cwd=source)
    # Old CMake projects also need the policy floor when debhelper invokes CMake.
    rules = source / "debian/rules"
    if rules.is_file():
        rules.chmod(0o755)


def build(spec, core=False):
    name, repo, sha = spec
    parent, source = checkout(spec)
    adapt(name, source, core)
    run("mk-build-deps", "--install", "--remove", "--tool",
        "apt-get -y --no-install-recommends", "debian/control", cwd=source)
    run("dpkg-buildpackage", "-b", "-us", "-uc", cwd=source)
    packages = sorted(p for p in parent.glob("*.deb") if "-dbgsym_" not in p.name)
    if not packages:
        raise RuntimeError(f"{name}: no binary packages")
    for p in packages:
        run("dpkg-deb", "--info", str(p))
    run("apt-get", "install", "-y", "--no-install-recommends", *map(str, packages))
    if not core:
        for p in packages:
            shutil.copy2(p, DIST / p.name)
        # Include exact patched source (including submodule contents) for redistribution.
        with tarfile.open(DIST / f"{name}-{sha[:12]}-source.tar.gz", "w:gz") as tar:
            tar.add(source, arcname=name, filter=lambda info: None if ".git" in Path(info.name).parts else info)
    return [{"package": run("dpkg-deb", "-f", str(p), "Package", capture=True).strip(),
             "version": run("dpkg-deb", "-f", str(p), "Version", capture=True).strip(),
             "file": p.name, "sha256": hashlib.sha256(p.read_bytes()).hexdigest()} for p in packages]


def smoke_dream_pipe():
    """Exercise the actual anonymous IQ pipe, not a seekable /dev/zero file."""
    with tempfile.TemporaryDirectory(prefix="dream-pipe-") as directory:
        root = Path(directory)
        status = root / "status.sock"
        env = {**ENV, "HOME": directory}
        env.pop("DISPLAY", None)
        with (root / "dream.stderr").open("w+b") as log:
            proc = subprocess.Popen(
                ["dream", "-c", "6", "--sigsrate", "48000",
                 "--audsrate", "48000", "-I", "-", "-O", "-",
                 "--status-socket", str(status)],
                stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                stderr=log, cwd=root, env=env, start_new_session=True)
            try:
                fd = proc.stdin.fileno()
                expected_pipe = os.readlink(f"/proc/self/fd/{fd}")
                assert expected_pipe.startswith("pipe:["), expected_pipe
                os.set_blocking(fd, False)
                sent = 0
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline:
                    assert proc.poll() is None, f"Dream exited early: {proc.returncode}"
                    # A recycled descriptor (e.g. the status socket) is also a failure.
                    assert os.readlink(f"/proc/{proc.pid}/fd/0") == expected_pipe, "Dream lost IQ stdin"
                    try:
                        sent += os.write(fd, bytes(4096))
                    except BlockingIOError:
                        pass
                    time.sleep(0.02)
                assert sent >= 48000 * 4 * 2, f"Dream consumed insufficient IQ: {sent} bytes fed"
                assert status.is_socket(), "Dream status socket not created"
                print(f"Dream anonymous IQ pipe retained; {sent} bytes fed")
            finally:
                if proc.poll() is None:
                    proc.kill()
                proc.wait(timeout=5)
                proc.stdin.close()
                log.seek(0)
                print(log.read().decode(errors="replace"))


def smoke(group):
    if group == "dream":
        helptext = subprocess.run(["dream", "--help"], capture_output=True, text=True, timeout=15, check=True)
        output = helptext.stdout + helptext.stderr
        for option in ("--status-socket", "--sigsrate", "--audsrate", "--snddevin", "--snddevout"):
            assert option in output, option
        linked = run("ldd", shutil.which("dream"), capture=True)
        assert "libfdk-aac" in linked and "not found" not in linked
        smoke_dream_pipe()
    elif group == "dab":
        run("/usr/bin/python3", "-c", "from pycsdr.modules import Buffer; from pycsdr.types import Format; from csdreti.modules import EtiDecoder, csdreti_version, version; d=EtiDecoder(); d.setMetaWriter(Buffer(Format.CHAR)); d.setServiceIdFilter([0]); print(csdreti_version,version)")
        run("apt-get", "install", "-y", "dablin")
    elif group == "voice":
        run("/usr/bin/python3", "-c", "from digiham.modules import version,digiham_version,MbeSynthesizer; print(version,digiham_version)")
    elif group == "skimmer":
        for executable in ("csdr-cwskimmer", "csdr-rttyskimmer"):
            assert shutil.which(executable), executable
    elif group == "hd-radio":
        assert shutil.which("nrsc5")
        run("nrsc5", "-v")
    elif group == "aviation":
        for executable in ("acarsdec", "dumpvdl2", "dumphfdl"):
            assert shutil.which(executable), executable
    elif group == "uat":
        executable = shutil.which("dump978")
        assert executable, "UAT executable missing"
        result = subprocess.run([executable, "--help"], capture_output=True, text=True, timeout=10)
        assert result.returncode in (0, 64), result.stderr
        assert "--stdin" in result.stderr + result.stdout
        assert "--raw-port" in result.stderr + result.stdout
        result = subprocess.run([executable, "--stdin", "--format", "CS16H", "--raw-stdout", "--raw-port", "127.0.0.1:0"], input=b"", capture_output=True, timeout=10)
        assert result.returncode == 0, result.stderr
    elif group == "data":
        assert shutil.which("multimon-ng")
        run("/usr/bin/python3", "-c", "import js8py")
    elif group == "rds":
        run("redsea", "--version")
    # Verify that each installed Python extension and shared library resolves dependencies.
    for pkg in DIST.glob("*.deb"):
        package = run("dpkg-deb", "-f", str(pkg), "Package", capture=True).strip()
        for line in run("dpkg-query", "-L", package, capture=True).splitlines():
            p = Path(line)
            if p.is_file() and not p.is_symlink() and (".so" in p.name):
                linked = run("ldd", str(p), capture=True)
                assert "not found" not in linked, (p, linked)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("group", choices=[*LOCK["groups"], "system"])
    args = parser.parse_args()
    validate_target()
    WORK.mkdir(exist_ok=False)
    DIST.mkdir(exist_ok=False)
    ENV.update({"DEBFULLNAME": "OpenWebRX-Advanced", "DEBEMAIL": "Iu-yang1@users.noreply.github.com"})
    report = {"target": LOCK["target"], "group": args.group, "sources": [], "packages": []}
    if args.group == "system":
        # Distribution packages are validated, not repackaged or silently installed on the station.
        for package in LOCK["systemPackages"]:
            candidate = run("apt-cache", "policy", package, capture=True)
            report.setdefault("system", {})[package] = candidate
        (DIST / "build-report.json").write_text(json.dumps(report, indent=2) + "\n")
        return
    if args.group in LOCK["needsCore"]:
        for spec in LOCK["core"]:
            report.setdefault("core_fixture", []).extend(build(spec, core=True))
    for spec in LOCK["groups"][args.group]:
        report["sources"].append(spec)
        report["packages"].extend(build(spec))
    smoke(args.group)
    report["smoke"] = "passed"
    (DIST / "build-report.json").write_text(json.dumps(report, indent=2) + "\n")
    (DIST / "SHA256SUMS").write_text("".join(
        hashlib.sha256(p.read_bytes()).hexdigest() + "  " + p.name + "\n"
        for p in sorted(DIST.iterdir()) if p.is_file()
    ))


if __name__ == "__main__":
    main()
