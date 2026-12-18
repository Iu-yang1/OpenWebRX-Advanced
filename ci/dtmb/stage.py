"""Refresh the verified Resolute test bundle with the same-run application and TV backend."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


station = Path("station")
manifest = station / "manifest.json"
data = json.loads(manifest.read_text())
assert data["complete"] and data["target"]["architecture"] == "amd64"
assert data["target"]["version"] == "26.04"
packages = data["packages"]
for name in ("openwebrx", "openwebrx-dtmb"):
    if name in packages:
        (station / packages[name]["file"]).unlink()
    source = next(Path("updates").glob(name + "_*.deb"))
    package, version, arch = [
        subprocess.check_output(["dpkg-deb", "-f", source, field], text=True).strip()
        for field in ("Package", "Version", "Architecture")
    ]
    assert package == name and arch in ("all", "amd64") and version == {"openwebrx": "1.2.133+advanced.v2.3.0~dev1", "openwebrx-dtmb": "2.3.0~dev1-1"}[name]
    target = station / "packages" / source.name
    shutil.copyfile(source, target)
    packages[name] = dict(file=str(target.relative_to(station)), version=version,
                          architecture=arch, group="application" if arch == "all" else "dtmb",
                          sha256=sha(target))
manifest.write_text(json.dumps(data, indent=2) + "\n")
with (station / "Packages").open("wb") as output:
    subprocess.run(["dpkg-scanpackages", "packages", "/dev/null"], cwd=station, stdout=output, check=True)
(station / "SHA256SUMS").write_text("".join(
    f"{sha(path)}  {path.relative_to(station)}\n" for path in sorted(station.rglob("*"))
    if path.is_file() and path.name != "SHA256SUMS"))
