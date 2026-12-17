"""Assemble one station upgrade from successful decoder jobs in the same run."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent

def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()

def field(path, key):
    return subprocess.check_output(["dpkg-deb", "-f", str(path), key], text=True).strip()

def assemble(inputs, dest, lock=None):
    if lock is None:
        lock = json.loads((HERE / "sources.json").read_text())
    dest.mkdir()
    packages = dest / "packages"
    packages.mkdir()
    reports = dest / "reports"
    reports.mkdir()
    rows = {}
    def add(path, group):
        name, version, arch = [field(path, key) for key in ("Package", "Version", "Architecture")]
        if arch not in (lock["target"]["architecture"], "all"):
            raise ValueError(f"Wrong architecture: {path}: {arch}")
        if name in rows:
            raise ValueError(f"Duplicate package {name}")
        shutil.copy2(path, packages / path.name)
        rows[name] = dict(version=version, architecture=arch, file="packages/" + path.name,
                          group=group, sha256=sha(path))
    for group, required in {**lock["bundlePackages"], "system": lock["systemPackages"]}.items():
        folder = inputs / ("resolute-amd64-" + group)
        report = json.loads((folder / "build-report.json").read_text())
        if report["group"] != group or report["target"] != lock["target"] or report["smoke"] != "passed":
            raise ValueError(f"Missing successful build report: {group}")
        shutil.copy2(folder / "build-report.json", reports / (group + ".json"))
        checks = {}
        for line in (folder / "SHA256SUMS").read_text().splitlines():
            digest, filename = line.split("  ", 1)
            checks[filename] = digest
        available = {}
        for path in sorted(folder.glob("*.deb")):
            if checks.get(path.name) != sha(path):
                raise ValueError(f"Invalid checksum: {path}")
            name = field(path, "Package")
            if name in available:
                raise ValueError(f"{group}: duplicate package {name}")
            available[name] = path
        for name in required:
            if name not in available:
                raise ValueError(f"{group}: missing {name}")
            add(available[name], group)
    apps = list((inputs / "application").glob("openwebrx_*_all.deb"))
    if len(apps) != 1:
        raise ValueError("Expected one application DEB")
    add(apps[0], "application")
    tv = inputs / "application" / "openwebrx-dtmb.deb"
    if tv.exists():
        add(tv, "dtmb")
    manifest = dict(target=lock["target"], packages=rows, features=lock["features"],
                    pending=lock["pending"], complete=not any(
                        "pending" in group.split("+") for group in lock["features"].values()),
                    external_requirements={"speech": "configured Whisper service"},
                    release_review={"tetra": "Confirm matching source and redistribution terms for original upstream binary.",
                                    "softmbe": "Review applicable codec patents and licensing before public release."})
    (dest / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    for name in ("install.sh", "verify_station.py"):
        shutil.copy2(HERE / name, dest / name)
    # APT takes package names from this index, not local DEB command-line arguments.
    with (dest / "Packages").open("wb") as output:
        subprocess.run(["dpkg-scanpackages", "packages", "/dev/null"], cwd=dest,
                       stdout=output, check=True)
    (dest / "SHA256SUMS").write_text("".join(
        f"{sha(p)}  {p.relative_to(dest)}\n" for p in sorted(dest.rglob("*")) if p.is_file()
        and p.name != "SHA256SUMS"))
    print("Bundle packages:", len(rows), "complete:", manifest["complete"], "pending:", manifest["pending"])
    return manifest

if __name__ == "__main__":
    assemble(Path(sys.argv[1]), Path(sys.argv[2]))
