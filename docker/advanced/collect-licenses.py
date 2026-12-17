"""Inventory every installed DEB and preserve its shipped copyright notice."""
import json
from pathlib import Path
import re
import shutil
import subprocess

ROOT = Path("/usr/share/openwebrx-advanced/licenses")
ROOT.mkdir(parents=True, exist_ok=True)
NOTICES = ROOT / "copyright"
NOTICES.mkdir(exist_ok=True)
manifest = json.loads((ROOT.parent / "image-manifest.json").read_text())
source_lock = json.loads((ROOT.parent / "source-lock.json").read_text())
format_string = (
    "${binary:Package}\t${Version}\t${Architecture}\t"
    "${source:Package}\t${source:Version}\t${db:Status-Abbrev}\n"
)
rows = []
for line in subprocess.check_output(["dpkg-query", "-W", "-f=" + format_string], text=True).splitlines():
    name, version, arch, source, source_version, status = line.split("\t")
    if not status.startswith(("ii", "hi")):
        continue
    package = name.split(":")[0]
    copyright_file = Path("/usr/share/doc") / package / "copyright"
    row = {"package": name, "version": version, "architecture": arch,
           "source_package": source or package, "source_version": source_version or version,
           "license_file": None, "declared_license_fields": [],
           "notice_status": "missing_shipped_copyright"}
    if copyright_file.is_file():
        target = NOTICES / (name + ".txt")
        shutil.copyfile(copyright_file, target)
        content = target.read_text(errors="replace")
        row["license_file"] = str(target.relative_to(ROOT))
        row["declared_license_fields"] = sorted(set(re.findall(r"^License:\s*(.+)$", content, re.M)))
        row["notice_status"] = "copied_shipped_copyright"
    if package in manifest["packages"]:
        group = manifest["packages"][package]["group"]
        row["bundle_group"] = group
        row["source_refs"] = source_lock["groups"].get(group, [])
    if package == "dxlaprs-tetra":
        row["binary_provenance"] = source_lock["upstreamBinaryPackages"]["tetra"]
        row["review"] = "Exact binary's license and corresponding source unverified"
    elif package in ("codecserver-driver-softmbe-neo", "libmbe-neo2"):
        row["review"] = "Source licenses identified; codec patent rights not established by copyright license"
    rows.append(row)
shutil.copytree("/usr/share/common-licenses", ROOT / "common-licenses", dirs_exist_ok=True)
(ROOT / "packages.json").write_text(json.dumps({"schema": 1, "packages": rows}, indent=2) + "\n")
