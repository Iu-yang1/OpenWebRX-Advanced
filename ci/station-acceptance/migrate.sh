#!/usr/bin/env bash
# Disposable container only: actual DEB transaction, no physical SDR/systemd.
set -euo pipefail
old=$(realpath "$1")
new=$(realpath "$2")
core=$(realpath "$3")
root=$(realpath "$(dirname "$0")/../..")
export DEBIAN_FRONTEND=noninteractive CMAKE_POLICY_VERSION_MINIMUM=3.5
apt-get update
apt-get install -y --no-install-recommends git ca-certificates build-essential cmake pkg-config dpkg-dev debhelper devscripts equivs python3 sox
printf '#!/bin/sh\nexit 101\n' >/usr/sbin/policy-rc.d
chmod +x /usr/sbin/policy-rc.d
(cd "$core" && sha256sum -c SHA256SUMS)
apt-get install -y --no-install-recommends "$core"/libcsdr0_*.deb "$core"/libcsdr-dev_*.deb "$core"/python3-csdr_*.deb "$core"/nmux_*.deb "$core"/csdr_*.deb
# Soak builds current native packages but migrates from historical Test6 app.
# Actual candidate bundle still installs every package from its own manifest.
shopt -s nullglob
extensions=("$core"/openwebrx-dsp-native_*.deb "$core"/openwebrx-deepfilternet_*.deb)
if (( ${#extensions[@]} )); then
    apt-get install -y --no-install-recommends "${extensions[@]}"
fi
shopt -u nullglob
# Build real connector dependency, not a fake Provides package.
work=$(mktemp -d)
git clone https://github.com/luarvique/owrx_connector.git "$work/source"
git -C "$work/source" checkout --detach 5b014234cf0f1f49b01ec85f8b29d04c471d28ac
(cd "$work/source" && mk-build-deps --install --remove --tool 'apt-get -y --no-install-recommends' debian/control && dpkg-buildpackage -b -us -uc)
apt-get install -y --no-install-recommends "$work"/*.deb
# Test5 baseline: use actual prior bundle installer up to service management.
# Only the container's service-management boundary is substituted.
if grep -q 'packages_only=' "$old/install.sh"; then
    (cd "$old" && bash install.sh --packages-only)
else
    sed '/^systemctl enable codecserver$/,$d' "$old/install.sh" > "$old/install-package-test.sh"
    (cd "$old" && bash install-package-test.sh)
fi
mkdir -p /etc/systemd/system/openwebrx.service.d /opt/openwebrx-drm/rafael/bin
printf '#!/bin/sh\nexit 0\n' > /opt/openwebrx-drm/rafael/bin/dream
chmod 755 /opt/openwebrx-drm/rafael/bin/dream
printf '[Service]\nEnvironment="PATH=/opt/openwebrx-drm/rafael/bin:/usr/bin"\n' >/etc/systemd/system/openwebrx.service.d/91-drm-rafael.conf
printf '\n# migration fixture\n' >> /etc/openwebrx/openwebrx.conf
printf '{"migration_fixture":true}\n' >/var/lib/openwebrx/settings.json
printf '[]\n' >/var/lib/openwebrx/users.json
printf '[]\n' >/var/lib/openwebrx/bookmarks.json
protected=(/etc/openwebrx/openwebrx.conf /var/lib/openwebrx/settings.json /var/lib/openwebrx/users.json /var/lib/openwebrx/bookmarks.json /etc/systemd/system/openwebrx.service.d/91-drm-rafael.conf /opt/openwebrx-drm/rafael/bin/dream /etc/codecserver/codecserver.conf)
sha256sum "${protected[@]}" > "$work/protected.sha"
# Use updated installation logic from this acceptance commit with the verified
# Test6 binaries. Rebuild the checksum manifest for the two script replacements.
(cd "$new" && sha256sum -c SHA256SUMS)
cp "$root/ci/native-decoders/install.sh" "$new/install.sh"
cp "$root/ci/native-decoders/verify_station.py" "$new/verify_station.py"
(cd "$new" && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS)
(cd "$new" && bash install.sh --packages-only)
sha256sum -c "$work/protected.sha"
dpkg-query -W openwebrx openwebrx-js8-decoder python3-csdr
/usr/bin/python3 - "$new/manifest.json" "$new" <<'PY'
import sys, json
sys.path.insert(0, sys.argv[2])
from verify_station import verify_packages
verify_packages(json.load(open(sys.argv[1])))
PY
# Repeated install must retain the newly installed candidate package versions.
# This also catches a migration accidentally reverting to the original CSDR.
dpkg-query -W libcsdr0 python3-csdr satdump satdump-data
# Repeat the real package transaction to verify idempotence.
(cd "$new" && bash install.sh --packages-only)
sha256sum -c "$work/protected.sha"
apt-get check
test -z "$(dpkg --audit)"
# Reproduce the station's exact file-ownership failure with a minimal synthetic
# monolithic DEB, not a claim of testing the actual 2.0 Alpha binary.
satdump_candidate_version=$(dpkg-query -W -f='${Version}' satdump)
if [[ $satdump_candidate_version == *+owrx2 || $satdump_candidate_version == *+owrx3 || $satdump_candidate_version == *+owrx4 ]]; then
    header=usr/include/satdump/common/audio/audio_sink.h
    dpkg-deb -x "$new"/packages/satdump-data_*.deb "$work/data-payload"
    test -f "$work/data-payload/$header"
    dpkg --remove satdump satdump-data
    fixture="$work/monolithic"
    mkdir -p "$fixture/DEBIAN" "$fixture/$(dirname "$header")"
    cp "$work/data-payload/$header" "$fixture/$header"
    cat >"$fixture/DEBIAN/control" <<'EOF'
Package: satdump
Version: 2.0.0-alpha-712f1c9
Architecture: amd64
Maintainer: Migration fixture <test@example.org>
Description: Synthetic monolithic SatDump file ownership fixture
EOF
    dpkg-deb --build "$fixture" "$work/monolithic.deb"
    dpkg -i "$work/monolithic.deb"
    dpkg-query -S "/$header" | grep -Fx "satdump: /$header"
    # The station also had unconfigured core/application packages after APT failed.
    dpkg --unpack "$new"/packages/python3-csdr_*.deb "$new"/packages/openwebrx_*.deb
    test -n "$(dpkg --audit)"
    (cd "$new" && bash install.sh --packages-only)
    dpkg-query -S "/$header" | grep -Fx "satdump-data: /$header"
    test "$(dpkg-query -W -f='${Version}' satdump)" = "$(dpkg-query -W -f='${Version}' satdump-data)"
    test "$(dpkg-query -W -f='${Version}' satdump)" = "$satdump_candidate_version"
    sha256sum -c "$work/protected.sha"
    apt-get check
    test -z "$(dpkg --audit)"
    (cd "$new" && bash install.sh --packages-only)
    sha256sum -c "$work/protected.sha"
    apt-get check
    test -z "$(dpkg --audit)"
    echo "Monolithic SatDump downgrade, interrupted transaction recovery and repeated install passed."
fi
echo "Actual Test5 -> candidate DEB migration and repeated install passed; service/RF acceptance remains on station."
