#!/usr/bin/env bash
set -euo pipefail
printf '#!/bin/sh\nexit 101\n' >/usr/sbin/policy-rc.d
chmod +x /usr/sbin/policy-rc.d
bash /station/install.sh --packages-only
openwebrx --version 2>&1 | grep -F 'advanced.v2.3.0.dev1'
openwebrx-dtmb 10000000 8 4 </dev/null
python3 - <<'PY'
import json, subprocess
for package, row in json.load(open('/station/manifest.json'))['packages'].items():
    version = subprocess.check_output(['dpkg-query', '-W', '-f=${Version}', package], text=True)
    assert version == row['version'], (package, version, row['version'])
PY
export HOME=/tmp
runuser -u openwebrx -- codecserver &
runuser -u openwebrx -- openwebrx &
for i in {1..60}; do
    if python3 -c 'import urllib.request; assert b"obs-tv-window" in urllib.request.urlopen("http://localhost:8073/",timeout=4).read()'; then
        exit 0
    fi
    sleep 2
done
exit 1
