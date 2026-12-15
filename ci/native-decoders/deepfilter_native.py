"""Build the pinned DeepFilterNet3 native backend and isolated station package."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[2]
PIN = "978576aa8400552a4ce9730838c635aa30db5e61"
TOOLCHAIN = "1.75.0"  # upstream locked time 0.3.28 fails on newer Rust inference rules


def replace(path, old, new):
    data = path.read_text()
    if data.count(old) != 1:
        raise RuntimeError(f"{path}: pinned upstream anchor changed: {old!r}")
    path.write_text(data.replace(old, new, 1))


def build_library(source, cargo, run):
    replace(source/"libDF/Cargo.toml", 'path = "src/lib.rs"',
            'path = "src/lib.rs"\ncrate-type = ["cdylib", "rlib"]')
    shutil.copy2(ROOT/"native/dsp/deepfilter_ffi.rs", source/"libDF/src/capi.rs")
    # Upstream skips STFT/history advancement on silence; unsuitable for a
    # continuous, time-aligned receiver stream or draining its lookahead.
    replace(source/"libDF/src/tract.rs",
            """        let rms = e / noisy.len() as f32;
        if rms < 1e-7 {
            enh.fill(0.);
            return Ok(-15.);
        }""",
            """        // Advance analysis, recurrence and synthesis even on silence.
        let _ = e;""")
    env = {**os.environ, "CARGO_NET_GIT_FETCH_WITH_CLI": "true",
           "CARGO_PROFILE_RELEASE_LTO": "false", "CARGO_BUILD_JOBS": "2"}
    subprocess.run([str(cargo), "+"+TOOLCHAIN, "build", "--locked", "--release",
                    "-p", "deep_filter", "--no-default-features", "--features", "capi", "--lib"],
                   cwd=source, env=env, check=True)
    result = source/"target/release/libdf.so"
    if not result.is_file():
        raise RuntimeError("Missing DeepFilterNet native library")
    return result


def station_package(root, work, dist, lock, checkout, run):
    spec = lock["deepfilterNativeSource"]
    if spec[2] != PIN:
        raise RuntimeError("DeepFilterNet source pin mismatch")
    run("apt-get", "install", "-y", "--no-install-recommends", "curl")
    installer = work/"rustup-init"
    url = "https://static.rust-lang.org/rustup/archive/1.28.2/x86_64-unknown-linux-gnu/rustup-init"
    run("curl", "-fL", "--retry", "3", url, "-o", str(installer))
    run("curl", "-fL", "--retry", "3", url+".sha256", "-o", str(installer)+".sha256")
    expected = Path(str(installer)+".sha256").read_text().split()[0]
    if hashlib.sha256(installer.read_bytes()).hexdigest() != expected:
        raise RuntimeError("Rustup installer checksum mismatch")
    installer.chmod(0o755)
    env = {**os.environ, "RUSTUP_HOME": str(work/"rustup"), "CARGO_HOME": str(work/"cargo")}
    subprocess.run([str(installer), "-y", "--no-modify-path", "--profile", "minimal",
                    "--default-toolchain", TOOLCHAIN], env=env, check=True)
    # Keep the toolchain and crates private to the disposable build container.
    os.environ.update({k: env[k] for k in ("RUSTUP_HOME", "CARGO_HOME")})
    _, source = checkout(spec)
    lib = build_library(source, work/"cargo/bin/cargo", run)
    package, version = "openwebrx-deepfilternet", "0.5.6+advanced.resolute1"
    stage = work/package
    native = stage/"usr/lib/openwebrx-advanced"
    docs = stage/"usr/share/doc"/package
    control = stage/"DEBIAN"
    for path in (native, docs, control):
        path.mkdir(parents=True)
    shutil.copy2(lib, native/"libowrx_deepfilter.so")
    for name in ("LICENSE", "LICENSE-MIT", "LICENSE-APACHE"):
        shutil.copy2(source/name, docs/name)
    (docs/"build-info.json").write_text(json.dumps({
        "upstream": spec, "rust": TOOLCHAIN, "model": "DeepFilterNet3_onnx.tar.gz",
        "model_sha256": hashlib.sha256((source/"models/DeepFilterNet3_onnx.tar.gz").read_bytes()).hexdigest(),
        "cargo_lock_sha256": hashlib.sha256((source/"Cargo.lock").read_bytes()).hexdigest(),
    }, indent=2)+"\n")
    (control/"control").write_text(f"Package: {package}\nVersion: {version}\nArchitecture: amd64\n"
        "Maintainer: OpenWebRX-Advanced contributors <Iu-yang1@users.noreply.github.com>\n"
        "Depends: libc6, libgcc-s1\n"
        "Description: Native DeepFilterNet3 speech enhancement for OpenWebRX\n"
        " Embedded ONNX model and Rust/Tract streaming inference; no Python ML dependencies.\n")
    deb = dist/f"{package}_{version}_amd64.deb"
    run("dpkg-deb", "--build", "--root-owner-group", str(stage), str(deb))
    run("apt-get", "install", "-y", "--no-install-recommends", str(deb))
    with tarfile.open(dist/"deepfilternet-native-source.tar.gz", "w:gz") as archive:
        archive.add(source, arcname="DeepFilterNet", filter=lambda info: None if
                    any(p in (".git", "target") for p in Path(info.name).parts) else info)
        archive.add(Path(__file__), arcname="openwebrx/deepfilter_native.py")
        archive.add(root/"native/dsp/deepfilter_ffi.rs", arcname="openwebrx/deepfilter_ffi.rs")
    return {"package": package, "version": version, "file": deb.name,
            "sha256": hashlib.sha256(deb.read_bytes()).hexdigest()}


if __name__ == "__main__":
    source = Path(sys.argv[1]).resolve()
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=source, text=True).strip()
    if revision != PIN:
        raise RuntimeError("Unexpected DeepFilterNet checkout")
    print(build_library(source, "cargo", subprocess.run))
