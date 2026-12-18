#!/usr/bin/env bash
set -euo pipefail
variant=$1
case "$variant" in standard|full-local) ;; *) echo "Unknown image variant: $variant" >&2; exit 2;; esac
export DEBIAN_FRONTEND=noninteractive
cd /bundle
sha256sum -c SHA256SUMS
test "$(dpkg --print-architecture)" = amd64
printf '#!/bin/sh\nexit 101\n' >/usr/sbin/policy-rc.d
chmod 755 /usr/sbin/policy-rc.d
apt-get update
apt-get install -y --no-install-recommends python3 ca-certificates curl tini util-linux usbutils
# Keep the same manifest and exact package payloads as the native release.
# The standard candidate omits packages already flagged for redistribution review.
python3 - "$variant" <<'PY'
import json
from pathlib import Path
import sys
m = json.loads(Path("manifest.json").read_text())
assert m["complete"] and m["target"]["architecture"] == "amd64"
assert m["target"]["version"] == "26.04"
excluded = {"dxlaprs-tetra", "codecserver-driver-softmbe-neo", "libmbe-neo2"} if sys.argv[1] == "standard" else set()
rows = {k: v for k, v in m["packages"].items() if k not in excluded}
assert {"openwebrx", "libcsdr0", "python3-csdr", "openwebrx-dsp-native", "openwebrx-deepfilternet"} <= rows.keys()
Path("/tmp/owrx-packages").write_text("".join("/bundle/" + v["file"] + "\n" for v in rows.values()))
m["packages"] = rows
m["image_variant"] = "full" if sys.argv[1] == "full-local" else sys.argv[1]
m["image_excluded_packages"] = sorted(excluded)
m["complete"] = not excluded
m["features"] = {k: v for k, v in m["features"].items() if not (excluded and k in {"tetra", "digital_voice_digiham"})}
Path("/usr/share/openwebrx-advanced").mkdir(parents=True, exist_ok=True)
Path("/usr/share/openwebrx-advanced/image-manifest.json").write_text(json.dumps(m, indent=2) + "\n")
PY
mapfile -t packages </tmp/owrx-packages
apt-get install -y --no-install-recommends "${packages[@]}" /connector-debs/*.deb \
    soapysdr-tools soapysdr-module-rtlsdr soapysdr-module-airspy soapysdr-module-airspyhf \
    soapysdr-module-hackrf soapysdr-module-remote soapysdr-module-plutosdr soapysdr-module-lms7
if [[ $variant == standard ]]; then
    for name in dxlaprs-tetra codecserver-driver-softmbe-neo libmbe-neo2; do
        if dpkg-query -W -f='${db:Status-Abbrev}' "$name" 2>/dev/null | grep -q '^ii'; then
            echo "Excluded component installed transitively: $name" >&2
            exit 1
        fi
    done
else
    if ! grep -q '^\[device:softmbe\]' /etc/codecserver/codecserver.conf; then
        printf '\n[device:softmbe]\ndriver=softmbe\n' >> /etc/codecserver/codecserver.conf
    fi
    touch /usr/share/openwebrx-advanced/local-codec
fi
python3 - <<'PY'
import json
import subprocess
from pathlib import Path
m = json.loads(Path("/usr/share/openwebrx-advanced/image-manifest.json").read_text())
for name, row in m["packages"].items():
    actual = subprocess.check_output(["dpkg-query", "-W", "-f=${Version}", name], text=True)
    assert actual == row["version"], (name, actual, row["version"])
PY
apt-get check
test -z "$(dpkg --audit)"
rm -f /usr/sbin/policy-rc.d /tmp/owrx-packages
apt-get clean
rm -rf /var/lib/apt/lists/*
