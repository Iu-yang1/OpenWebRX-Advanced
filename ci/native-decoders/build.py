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
import urllib.request

from compat import port_dump978, replace_required, port_dump1090, port_digiham
from stream_probe import probe_stream, probe_nrsc5, probe_codecserver
from extra_recipes import prepare_extra_recipe
from js8_legacy import build_js8, smoke_js8
from csdr_exec import port as port_csdr_exec
from pycsdr_lifetime import port as port_pycsdr_lifetime
from receiver_dsp_native import build_extensions
from deepfilter_native import station_package as build_deepfilter
from dream_audio import port_dream_audio
from dream_xhe import port_xhe_framing
from dream_pcm_probe import port_dream_pcm_probe, RESAMPLER_TEST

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
    prepare_extra_recipe(name, source)
    control = source / "debian/control"
    if not control.is_file():
        raise RuntimeError(f"{name}: upstream Debian recipe missing")
    data = control.read_text()
    if name == "dream":
        port_dream_audio(source)
        port_xhe_framing(source)
        port_dream_pcm_probe(source)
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
    if name == "pycsdr":
        port_pycsdr_lifetime(source)
        if not core:
            data = data.replace("libcsdr0 (>= 0.18.45)", "libcsdr0 (>= 0.18.45+advanced.resolute3)")
            data = data.replace("libcsdr-dev (>= 0.18.45)", "libcsdr-dev (>= 0.18.45+advanced.resolute3)")
    if name == "csdr":
        port_csdr_exec(source)
        data = data.replace("Build-Depends:", "Build-Depends: cmake, pkg-config,")
    if name in ("dumpvdl2", "dumphfdl"):
        data = data.replace("Build-Depends:", "Build-Depends: libglib2.0-dev,")
    if name == "msk144decoder":
        data = data.replace("Uploaders: Alexander Sholohov\n", "")
    if name == "rade":
        data = data.replace("Build-Depends:", "Build-Depends: curl,")
    if name == "dump1090":
        data = data.replace("libncurses5-dev", "libncurses-dev")
        port_dump1090(source)
    if name == "digiham":
        port_digiham(source)
    if name == "dxlaprs-lora":
        replace_required(source / "src/lorarx.c", "         else if (h[1U]=='J') {",
            "         else if (h[1U]=='j') {\n"
            "            osi_NextArg(jpipename, 1024ul);\n"
            "            if (!jpipename[0U]) Error(\"-j file/pipe\", 13ul);\n"
            "         }\n"
            "         else if (h[1U]=='J') {")
    if name == "dump978":
        port_dump978(source)
        data = data.replace("libboost-system-dev, ", "")
    control.write_text(data)
    compat = source / "debian/compat"
    if compat.is_file() and int(compat.read_text().strip()) < 10:
        compat.write_text("10\n")
    if not core:
        version = run("dpkg-parsechangelog", "-SVersion", cwd=source, capture=True).strip()
        run("dch", "--newversion", version + {"msk144decoder": "+advanced.resolute2", "rade": "+advanced.resolute2", "dream": "+advanced.resolute5", "dump1090": "+advanced.resolute4", "csdr": "+advanced.resolute3", "pycsdr": "+advanced.resolute4", "digiham": "+advanced.resolute2", "dxlaprs-lora": "+advanced.resolute2", "dump978": "+advanced.resolute3", "dumpvdl2": "+advanced.resolute2", "dumphfdl": "+advanced.resolute2"}.get(name, "+advanced.resolute1"), "--distribution", "resolute",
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
    # Do not install the standalone ADS-B HTTP service into the receiver.
    if name == "dump1090":
        packages = [p for p in packages if p.name.startswith("dump1090-fa-minimal_")]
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


def smoke_dream_audio():
    """Real recorded AAC+SBR regression using full FDK, never the stripped Ubuntu codec."""
    # The fixture's name is misleading: RSCI playback identifies AAC+SBR.
    capture = WORK / "dream/source/test_data/drm-XHE-AAC-iq.rec"
    assert hashlib.sha256(capture.read_bytes()).hexdigest() == "2920daaf3bcb75322586d3ac8db5ebce62fed5a62f39f43881290b9be85cb633"
    with capture.open("rb") as f:
        assert f.read(4) == b"fio_"
    _, source = checkout(("fdk-aac-reference", "mstorsjo/fdk-aac", "716f4394641d53f0d79c9ddac3fa93b03a49f278"))
    build_dir = source.parent / "build"
    prefix = source.parent / "private"
    run("cmake", "-S", str(source), "-B", str(build_dir),
        "-DCMAKE_BUILD_TYPE=Release", "-DBUILD_SHARED_LIBS=ON",
        "-DCMAKE_INSTALL_LIBDIR=lib", f"-DCMAKE_INSTALL_PREFIX={prefix}")
    run("cmake", "--build", str(build_dir), "-j2")
    run("cmake", "--install", str(build_dir))
    with tempfile.TemporaryDirectory(prefix="dream-audio-") as tmp:
        root = Path(tmp)
        env = {**ENV, "HOME": tmp, "LD_LIBRARY_PATH": str(prefix / "lib")}
        env.pop("DISPLAY", None)
        linkage = subprocess.check_output(["ldd", shutil.which("dream")], env=env, text=True)
        assert str(prefix / "lib/libfdk-aac.so.2") in linkage, linkage
        pcm = root / "audio.pcm"
        log = root / "stderr.log"
        with pcm.open("wb") as audio, log.open("wb") as stderr:
            proc = subprocess.Popen(["dream", "-f", str(capture), "--audsrate", "48000",
                "-O", "-", "--status-socket", str(root / "status.sock")],
                stdin=subprocess.DEVNULL, stdout=audio, stderr=stderr, env=env, cwd=root)
            try:
                rc = proc.wait(timeout=18)
                assert rc == 0, f"Dream real-signal replay exited {rc}"
            except subprocess.TimeoutExpired:
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
        message = log.read_text(errors="replace")
        print(message[-12000:])
        assert "DecOpen" in message and "DRM PCM:" in message, "AAC decode did not reach real PCM"
        import array
        samples = array.array("h")
        samples.frombytes(pcm.read_bytes())
        nonzero = sum(x != 0 for x in samples)
        print(f"Real AAC+SBR RSCI replay: {len(samples)} PCM samples, {nonzero} nonzero")
        assert nonzero > 48000, "No usable PCM from the real AAC fixture"
        # Full FDK is an isolated reference in CI; the existing station
        # private library is still needed until runtime packaging is settled.
        (DIST / "dream-audio-report.json").write_text(json.dumps({
            "fixture": "AAC+SBR RSCI", "full_fdk": "2.0.3",
            "samples": len(samples), "nonzero": nonzero,
            "xhe_live_rf": "pending station retest"
        }, indent=2) + "\n")


def smoke_dream_resampler():
    source = WORK / "dream/source/src"
    with tempfile.TemporaryDirectory(prefix="dream-speex-") as tmp:
        test = Path(tmp) / "resample.cpp"
        exe = Path(tmp) / "resample"
        test.write_text(RESAMPLER_TEST)
        run("g++", "-std=c++17", "-O2", "-DHAVE_STDINT_H=1",
            "-I", str(source), str(test), str(source / "resample/speexresampler.cpp"),
            "-lspeexdsp", "-o", str(exe))
        run(str(exe))


def smoke(group):
    if group == "dream":
        helptext = subprocess.run(["dream", "--help"], capture_output=True, text=True, timeout=15, check=True)
        output = helptext.stdout + helptext.stderr
        for option in ("--status-socket", "--sigsrate", "--audsrate", "--snddevin", "--snddevout"):
            assert option in output, option
        linked = run("ldd", shutil.which("dream"), capture=True)
        assert "libfdk-aac" in linked and "not found" not in linked
        smoke_dream_pipe()
        smoke_dream_resampler()
        smoke_dream_audio()
    elif group == "dab":
        run("/usr/bin/python3", "-c", "from pycsdr.modules import Buffer; from pycsdr.types import Format; from csdreti.modules import EtiDecoder, csdreti_version, version; d=EtiDecoder(); d.setMetaWriter(Buffer(Format.CHAR)); d.setServiceIdFilter([0]); print(csdreti_version,version)")
        run("apt-get", "install", "-y", "dablin")
        probe_stream(["dablin", "-p", "-s", "0x0000"], rate=0, seconds=3)
    elif group == "voice":
        run("/usr/bin/python3", "-c", "from digiham.modules import version,digiham_version,MbeSynthesizer; print(version,digiham_version)")
        probe_codecserver()
    elif group == "skimmer":
        for executable in ("csdr-cwskimmer", "csdr-rttyskimmer"):
            assert shutil.which(executable), executable
            probe_stream([executable, "-f", "-r", "96000", "-n", "4"], rate=384000)
    elif group == "hd-radio":
        assert shutil.which("nrsc5")
        run("nrsc5", "-v")
        probe_nrsc5()
    elif group == "aviation":
        for executable in ("acarsdec", "dumpvdl2", "dumphfdl"):
            assert shutil.which(executable), executable
        probe_stream(["dumphfdl", "--iq-file", "-", "--sample-format", "CF32", "--sample-rate", "12000", "--output", "decoded:text:file:path=-", "--utc", "--centerfreq", "0", "0"], rate=96000)
        probe_stream(["dumpvdl2", "--iq-file", "-", "--sample-format", "S16_LE", "--oversample", "1", "--output", "decoded:text:file:path=-", "--decode-fragments", "--utc"], rate=420000)
        probe_stream(["acarsdec", "--sndfile", "/dev/stdin,subtype=6", "--output", "json:file"], rate=48000)
    elif group == "uat":
        executable = shutil.which("dump978")
        assert executable, "UAT executable missing"
        result = subprocess.run([executable, "--help"], capture_output=True, text=True, timeout=10)
        assert result.returncode in (0, 64), result.stderr
        assert "--stdin" in result.stderr + result.stdout
        assert "--raw-port" in result.stderr + result.stdout
        result = subprocess.run([executable, "--stdin", "--format", "CS16H", "--raw-stdout", "--raw-port", "127.0.0.1:0"], input=b"", capture_output=True, timeout=10)
        assert result.returncode == 0, result.stderr
        probe_stream([executable, "--stdin", "--format", "CF32H", "--raw-stdout"], rate=2000000)
    elif group == "data":
        assert shutil.which("multimon-ng")
        run("/usr/bin/python3", "-c", "import js8py")
        smoke_js8()
        probe_stream(["multimon-ng", "-", "-v0", "-c", "-a", "POCSAG512"], rate=44100)
    elif group == "rds":
        run("redsea", "--version")
        probe_stream(["redsea", "--input", "mpx", "--samplerate", "171000"], rate=342000)
    elif group == "aprs":
        assert Path("/usr/share/aprs-symbols/png").is_dir()
    elif group == "m17":
        probe_stream(["m17-demod", "-l"], rate=96000)
    elif group == "msk144":
        probe_stream(["msk144decoder"], rate=24000)
    elif group == "adsb":
        probe_stream(["dump1090", "--ifile", "-", "--iformat", "SC16", "--lat", "0", "--lon", "0", "--modeac", "--metric", "--raw"], rate=9600000)
    elif group == "freedv":
        for mode in ("1600", "700D", "700E"):
            probe_stream(["freedv_rx", mode, "-", "-"], rate=16000)
    elif group == "rade":
        probe_stream(["webrx_rade_decode"], rate=16000)
    elif group == "sonde":
        for exe in ("rs41mod", "dfm09mod", "mts01mod", "m10mod", "m20mod"):
            rate = 76800 if exe in ("m10mod", "m20mod") else 48000
            probe_stream([exe, "-", str(rate), "32", "--IQ", "0", "--json"], rate=rate*8)
    elif group == "lora":
        probe_stream(["lorarx", "-i", "/dev/stdin", "-r", "1000000", "-f", "f32", "-v", "-N", "-Q", "-j", "/dev/stdout"], rate=8000000)
    elif group == "tetra":
        executable = shutil.which("tetrarx")
        assert executable
        assert "not found" not in run("ldd", executable, capture=True)
        probe_stream([executable, "-i", "/dev/stdin", "-f", "f32", "-w", "/dev/stdout", "-c", "1", "-r", "96000", "-d", "18000,20000", "-t", "0,5000", "-j", "tetra-status.fifo"], rate=768000, fifo="tetra-status.fifo")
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
    parser.add_argument("group", choices=[*LOCK["groups"], "system", "core-hotfix"])
    args = parser.parse_args()
    validate_target()
    WORK.mkdir(exist_ok=False)
    DIST.mkdir(exist_ok=False)
    ENV.update({"DEBFULLNAME": "OpenWebRX-Advanced", "DEBEMAIL": "Iu-yang1@users.noreply.github.com"})
    report = {"target": LOCK["target"], "group": args.group, "sources": [], "packages": []}
    if args.group == "core-hotfix":
        for spec in LOCK["core"]:
            report["sources"].append(spec)
            report["packages"].extend(build(spec, core=False))
        report["sources"].extend(LOCK["dspNativeSources"])
        report["packages"].append(build_extensions(ROOT, WORK, DIST, LOCK, checkout, run))
        report["sources"].append(LOCK["deepfilterNativeSource"])
        report["packages"].append(build_deepfilter(ROOT, WORK, DIST, LOCK, checkout, run))
        ENV["OWRX_REQUIRE_DEEPFILTER"] = "1"
        ENV["OWRX_REQUIRE_NATIVE_DSP"] = "1"
        ENV["OWRX_SOAPY_TEST_PLUGIN"] = str(WORK / "soapy-test")
        run("/usr/bin/python3", "-m", "unittest", "discover", "-s", "integration",
            "-p", "test_native_receiver.py", "-v", cwd=ROOT)
        report["smoke"] = "passed"
        (DIST / "build-report.json").write_text(json.dumps(report, indent=2) + "\n")
        (DIST / "SHA256SUMS").write_text("".join(hashlib.sha256(p.read_bytes()).hexdigest() + "  " + p.name + "\n" for p in sorted(DIST.iterdir()) if p.is_file()))
        return
    if args.group == "system":
        # Fetch the actual distribution binaries so the user transfers one archive.
        for package in LOCK["systemPackages"]:
            candidate = run("apt-cache", "policy", package, capture=True)
            report.setdefault("system", {})[package] = candidate
            run("apt-get", "download", package, cwd=DIST)
        run("apt-get", "install", "-y", "--no-install-recommends", *LOCK["systemPackages"], "satdump")
        probe_stream(["rtl_433", "-r", "cf32:-", "-s", "250000", "-M", "time:utc", "-F", "kv", "-A", "-Y", "autolevel"], rate=2000000)
        probe_stream(["lame", "-r", "-m", "m", "--signed", "--bitwidth", "16", "-s", "24", "-b", "128", "-", "-"], rate=48000)
        for executable in ("jt9", "wsprd", "direwolf", "satdump"):
            assert shutil.which(executable), executable
        report["smoke"] = "passed"
        (DIST / "build-report.json").write_text(json.dumps(report, indent=2) + "\n")
        (DIST / "SHA256SUMS").write_text("".join(hashlib.sha256(p.read_bytes()).hexdigest() + "  " + p.name + "\n" for p in sorted(DIST.iterdir()) if p.is_file()))
        return
    if args.group in LOCK["needsCore"]:
        for spec in LOCK["core"]:
            report.setdefault("core_fixture", []).extend(build(spec, core=True))
        installer = (ROOT / "ci/native-decoders/install.sh").read_text()
        preflight = installer.split("# BEGIN CSDR package preflight\n", 1)[1].split("# END CSDR package preflight", 1)[0]
        run("bash", "-euc", preflight)
    for spec in LOCK["groups"][args.group]:
        report["sources"].append(spec)
        report["packages"].extend(build(spec))
    for item in LOCK.get("upstreamBinaryPackages", {}).get(args.group, []):
        target = DIST / item["file"]
        with urllib.request.urlopen(item["url"], timeout=45) as remote, target.open("wb") as local:
            shutil.copyfileobj(remote, local)
        assert hashlib.sha256(target.read_bytes()).hexdigest() == item["sha256"]
        for key in ("package", "version", "architecture"):
            assert run("dpkg-deb", "-f", str(target), key.title(), capture=True).strip() == item[key]
        run("dpkg", "-i", str(target))
        report.setdefault("upstream_binaries", []).append(item)
        report["packages"].append({k: item[k] for k in ("package", "version", "file", "sha256")})
    if args.group == "data":
        report["packages"].append(build_js8(run, WORK, DIST))
    smoke(args.group)
    report["smoke"] = "passed"
    (DIST / "build-report.json").write_text(json.dumps(report, indent=2) + "\n")
    (DIST / "SHA256SUMS").write_text("".join(
        hashlib.sha256(p.read_bytes()).hexdigest() + "  " + p.name + "\n"
        for p in sorted(DIST.iterdir()) if p.is_file()
    ))


if __name__ == "__main__":
    main()
