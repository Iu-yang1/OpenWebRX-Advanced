"""Rebuild only the legacy WAV decoder from authenticated Debian source."""
import hashlib
import os
from pathlib import Path
import random
import shutil
import struct
import subprocess
import tempfile
import wave

SOURCE_VERSION = "2.2.0+ds-5"
PACKAGE = "openwebrx-js8-decoder"
VERSION = SOURCE_VERSION + "+advanced.resolute1"


def build_js8(run, work, dist):
    parent = work / PACKAGE
    parent.mkdir()
    run("apt-get", "install", "-y", "--no-install-recommends", "debian-archive-keyring")
    # Source-only repository in disposable CI; no Debian binary dependencies.
    entry = Path("/etc/apt/sources.list.d/owrx-js8-source.list")
    entry.write_text("deb-src [signed-by=/usr/share/keyrings/debian-archive-keyring.gpg] https://deb.debian.org/debian trixie main\n")
    try:
        run("apt-get", "update")
        run("apt-get", "source", "js8call=" + SOURCE_VERSION, cwd=parent)
    finally:
        entry.unlink()
    source, = [p for p in parent.iterdir() if p.is_dir()]
    run("mk-build-deps", "--install", "--remove", "--tool",
        "apt-get -y --no-install-recommends", "debian/control", cwd=source)
    build = source / "owrx-build"
    run("cmake", "-S", str(source), "-B", str(build),
        "-DCMAKE_BUILD_TYPE=Release", "-DBoost_INCLUDE_DIR=/usr/include",
        "-Dhamlib_LIBRARY_DIRS=/usr/lib", "-DCMAKE_POLICY_VERSION_MINIMUM=3.5")
    run("cmake", "--build", str(build), "--target", "js8", "-j2")
    binary = build / "js8"
    deps = run("dpkg-shlibdeps", "-O", "-e" + str(binary), cwd=source, capture=True).strip()
    prefix = "shlibs:Depends="
    if not deps.startswith(prefix):
        raise RuntimeError("Missing JS8 runtime dependencies: " + deps)
    stage = parent / "package"
    (stage / "DEBIAN").mkdir(parents=True)
    (stage / "usr/bin").mkdir(parents=True)
    shutil.copy2(binary, stage / "usr/bin/owrx-js8")
    doc = stage / "usr/share/doc" / PACKAGE
    doc.mkdir(parents=True)
    shutil.copy2(source / "debian/copyright", doc / "copyright")
    (stage / "DEBIAN/control").write_text(
        f"Package: {PACKAGE}\nVersion: {VERSION}\nArchitecture: amd64\n"
        "Maintainer: OpenWebRX-Advanced contributors <Iu-yang1@users.noreply.github.com>\n"
        "Section: hamradio\nPriority: optional\n"
        f"Depends: {deps[len(prefix):]}\n"
        "Description: Standalone JS8 WAV decoder for OpenWebRX\n")
    target = dist / f"{PACKAGE}_{VERSION}_amd64.deb"
    run("dpkg-deb", "--build", "--root-owner-group", str(stage), str(target))
    run("apt-get", "install", "-y", "--no-install-recommends", str(target))
    for item in parent.iterdir():
        if item.is_file() and (item.name.endswith(".dsc") or ".tar." in item.name):
            shutil.copy2(item, dist / item.name)
    return {"package": PACKAGE, "version": VERSION, "file": target.name,
            "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
            "source": "Debian trixie js8call=" + SOURCE_VERSION}


def smoke_js8():
    """Execute each supported WAV profile; noise only, not RF sensitivity."""
    rng = random.Random(8)
    env = {**os.environ, "OMP_NUM_THREADS": "2"}
    env.pop("DISPLAY", None)
    env.pop("WAYLAND_DISPLAY", None)
    with tempfile.TemporaryDirectory(prefix="owrx-js8-smoke-") as directory:
        root = Path(directory)
        help_result = subprocess.run(["owrx-js8", "--help"], cwd=root, env=env,
                                     capture_output=True, text=True, timeout=10, check=True)
        assert all(option in help_result.stdout + help_result.stderr
                   for option in ("--js8", "--sub-mode", "--depth"))
        for mode, seconds in (("A", 15), ("B", 10), ("C", 6), ("E", 30)):
            path = root / "261214_000000.wav"
            with wave.open(str(path), "wb") as wav:
                wav.setparams((1, 2, 12000, 0, "NONE", "not compressed"))
                wav.writeframes(struct.pack("<" + "h" * (12000 * seconds),
                    *(rng.randint(-32, 32) for _ in range(12000 * seconds))))
            result = subprocess.run(["owrx-js8", "--js8", "-b", mode, "-d", "3", str(path)],
                                    cwd=root, env=env, stdin=subprocess.DEVNULL,
                                    capture_output=True, text=True, timeout=120)
            print(mode, result.returncode, result.stdout, result.stderr, flush=True)
            assert result.returncode == 0 and "<DecodeFinished>" in result.stdout, mode
