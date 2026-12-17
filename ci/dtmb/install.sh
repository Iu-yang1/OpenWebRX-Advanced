#!/usr/bin/env bash
# Ubuntu 26.04 amd64. Existing stations keep their drivers, holds and configuration.
set -euo pipefail
cd -- "$(dirname -- "$0")"
[[ $EUID -eq 0 ]] || { echo "Run with sudo"; exit 1; }
sha256sum -c SHA256SUMS
. /etc/os-release
[[ $ID == ubuntu && $VERSION_ID == 26.04 && $(dpkg --print-architecture) == amd64 ]] || { echo "Requires Ubuntu 26.04 amd64"; exit 1; }
[[ $# -eq 0 || ( $# -eq 1 && $1 == --packages-only ) ]] || exit 2
if dpkg-query -W -f='${db:Status-Status}' openwebrx 2>/dev/null | grep -qx installed; then
    bash ./upgrade.sh "$@"
    openwebrx-dtmb 10000000 8 4 </dev/null
    exit 0
fi
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends --no-remove ./packages/*.deb ./connectors/*.deb \
    soapysdr-tools soapysdr-module-rtlsdr soapysdr-module-airspy soapysdr-module-airspyhf \
    soapysdr-module-hackrf soapysdr-module-remote soapysdr-module-plutosdr soapysdr-module-lms7
apt-get check
test -z "$(dpkg --audit)"
codec=/etc/codecserver/codecserver.conf
if ! grep -Eq '^[[:space:]]*\[device:softmbe\]' "$codec"; then
    printf '\n[device:softmbe]\ndriver=softmbe\n' >> "$codec"
fi
if [[ ${1:-} != --packages-only ]]; then
    systemctl daemon-reload
    systemctl enable codecserver openwebrx
    systemctl restart codecserver
    systemctl restart openwebrx
    systemctl is-active --quiet codecserver
    systemctl is-active --quiet openwebrx
    echo "Create the administrator with: sudo openwebrx admin adduser admin"
    echo "Open http://localhost:8073/"
fi
