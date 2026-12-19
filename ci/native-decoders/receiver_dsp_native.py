"""Build isolated native receiver DSP extensions from exact upstream sources."""
import hashlib
from pathlib import Path
import shutil
import tarfile
from soapy_gain import port as port_soapy


def build_extensions(root, work, dist, lock, checkout, run, install=True):
    run("apt-get", "install", "-y", "--no-install-recommends",
        "autoconf", "automake", "libtool", "libsoapysdr-dev", "nlohmann-json3-dev")
    package = "openwebrx-dsp-native"
    bookworm = 'VERSION_CODENAME=bookworm' in Path("/etc/os-release").read_text()
    version = "1.0.0+advanced.bookworm3" if bookworm else "1.0.0+advanced.resolute3"
    csdr_version = "0.18.45" if bookworm else "0.18.45+advanced.resolute3"
    stage = work / package
    native = stage / "usr/lib/openwebrx-advanced"
    native.mkdir(parents=True)
    docs = stage / "usr/share/doc" / package
    docs.mkdir(parents=True)
    control = stage / "DEBIAN"
    control.mkdir()
    kernel = root / "native/dsp/kernels.cpp"
    run("c++", "-O3", "-std=c++11", "-fPIC", "-shared", "-ffp-contract=off",
        str(kernel), "-o", str(native / "libowrx_dsp.so"))
    sources = []
    for spec in lock["dspNativeSources"]:
        name, _, _ = spec
        _, source = checkout(spec)
        sources.append((name, source))
        if name == "rnnoise":
            run("bash", "autogen.sh", cwd=source)
            run("./configure", "--disable-examples", "--disable-doc", cwd=source)
            run("make", "-j2", cwd=source)
            shutil.copy2(source / ".libs/librnnoise.so", native / "librnnoise-owrx.so")
            shutil.copy2(source / "COPYING", docs / "rnnoise-COPYING")
        elif name == "soapy-gain":
            port_soapy(source)
            run("cmake", "-S", str(source), "-B", str(source / "build"), "-DCMAKE_BUILD_TYPE=Release")
            run("cmake", "--build", str(source / "build"), "-j2")
            shutil.copy2(source / "build/soapy_connector_advanced", native)
            shutil.copy2(source / "LICENSE", docs / "connector-LICENSE")
    (docs / "copyright").write_text("OpenWebRX-Advanced native DSP kernel: GPL-3.0-or-later.\n"
                                    "See rnnoise-COPYING and connector-LICENSE for upstream licenses.\n")
    (control / "control").write_text(f"Package: {package}\nVersion: {version}\nArchitecture: amd64\n"
        "Maintainer: OpenWebRX-Advanced contributors <Iu-yang1@users.noreply.github.com>\n"
        f"Depends: libcsdr0 (>= {csdr_version}), libsoapysdr0.8, libc6, libstdc++6, libgcc-s1\n"
        "Description: Private native receiver DSP and Soapy driver readback\n"
        " RNNoise, SIMD IQ correction and an isolated Soapy connector.\n")
    deb = dist / f"{package}_{version}_amd64.deb"
    run("dpkg-deb", "--build", "--root-owner-group", str(stage), str(deb))
    if install:
        run("apt-get", "install", "-y", "--no-install-recommends", str(deb))
    run("ldd", str(native / "soapy_connector_advanced"))
    test_plugin = work / "soapy-test"
    test_plugin.mkdir()
    run("c++", "-O2", "-std=c++11", "-fPIC", "-shared",
        str(root / "native/dsp/test_soapy.cpp"), "-lSoapySDR", "-pthread",
        "-o", str(test_plugin / "libowrxgain_test.so"))
    with tarfile.open(dist / "receiver-dsp-native-source.tar.gz", "w:gz") as archive:
        archive.add(kernel, arcname="openwebrx/kernels.cpp")
        archive.add(Path(__file__), arcname="openwebrx/receiver_dsp_native.py")
        archive.add(Path(__file__).with_name("soapy_gain.py"), arcname="openwebrx/soapy_gain.py")
        for name, source in sources:
            archive.add(source, arcname=name, filter=lambda info: None if
                        any(p in (".git", "build", ".libs", ".deps", "autom4te.cache") for p in Path(info.name).parts) else info)
    return {"package": package, "version": version, "file": deb.name,
            "sha256": hashlib.sha256(deb.read_bytes()).hexdigest()}
