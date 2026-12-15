#!/usr/bin/env bash
# Disposable migration container only. Repack the tested JS8Py payload with
# newer version metadata to reproduce DragonOS hold semantics, not its code.
set -euo pipefail
bundle=$(realpath "$1")
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
dpkg-deb -R "$bundle"/packages/python3-js8py_*.deb "$work/fixture"
sed -i 's/^Version: .*/Version: 0.2.0/' "$work/fixture/DEBIAN/control"
dpkg-deb --build "$work/fixture" "$work/python3-js8py.deb"
dpkg -i "$work/python3-js8py.deb"
apt-mark hold python3-js8py
(cd "$bundle" && bash install.sh --packages-only)
test "$(dpkg-query -W -f='${db:Status-Abbrev} ${Version}' python3-js8py)" = 'hi  0.2.0'
apt-mark showhold | grep -Fx python3-js8py
/usr/bin/python3 - "$bundle" <<'PY'
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from verify_station import verify_packages
verify_packages(json.loads((Path(sys.argv[1]) / "manifest.json").read_text()))
import js8py
print("Held JS8Py retained and importable:", js8py.__file__)
PY
apt-get check
test -z "$(dpkg --audit)"
