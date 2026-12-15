#!/usr/bin/env bash
# Existing Ubuntu 26.04 amd64 OpenWebRX station upgrade.
set -euo pipefail
cd -- "$(dirname -- "$0")"
[[ $EUID -eq 0 ]] || { echo "Run as root"; exit 1; }
sha256sum -c SHA256SUMS
[[ $# -eq 0 || ( $# -eq 1 && $1 == --packages-only ) ]] || { echo "Usage: bash install.sh [--packages-only]"; exit 2; }
packages_only=${1:-}
. /etc/os-release
[[ $ID == ubuntu && $VERSION_ID == 26.04 && $(dpkg --print-architecture) == amd64 ]] || { echo "Wrong OS/architecture"; exit 1; }
/usr/bin/python3 -c 'import sys; assert sys.version_info[:2] == (3,14)'
# BEGIN CSDR package preflight
# Upstream 0.18.45 Debian releases still embed 0.18.2 in CMake/setup.py.
# Check the installed package release, not the stale embedded version string.
core_configured=true
for pkg in libcsdr0 python3-csdr; do
    metadata=$(dpkg-query -W -f='${db:Status-Abbrev} ${Version}' "$pkg" 2>/dev/null) || { echo "Missing CSDR package: $pkg" >&2; exit 1; }
    read -r status release <<<"$metadata"
    if [[ ! $status =~ ^[ih][iUFWt]$ || ! $release =~ ^([0-9]+:)?0\.18\.45($|[-+~]) ]]; then
        printf 'Expected installed %s release 0.18.45; found %s\n' "$pkg" "$metadata" >&2
        exit 1
    fi
    [[ $status == ii || $status == hi ]] || core_configured=false
    printf '%s: %s\n' "$pkg" "$release"
done
if $core_configured; then
    /usr/bin/python3 -c 'from pycsdr.modules import csdr_version, version, Buffer; print("CSDR embedded version:", csdr_version, "PyCSDR embedded version:", version)'
fi
# END CSDR package preflight
/usr/bin/python3 -c 'import json; m=json.load(open("manifest.json")); print("Bundle complete:", m["complete"], "Known gaps:", m["pending"])'
audit=$(dpkg --audit)
if [[ -n $audit ]]; then
    printf 'Resuming incomplete package transaction:\n%s\n' "$audit"
fi
# Back up the existing station configuration before any package maintainer scripts run.
umask 077
backup=$(mktemp -d /var/backups/owrx-upgrade.XXXXXXXX)
saved=()
for path in /etc/openwebrx /var/lib/openwebrx /etc/codecserver /etc/systemd/system/openwebrx.service.d; do
    [[ ! -e $path && ! -L $path ]] || saved+=("${path#/}")
done
if (("${#saved[@]}")); then
    tar -C / -cpf "$backup/station-config.tar" "${saved[@]}"
fi
umask 022
echo "Station configuration backup: $backup"
# Resolve ordinary OS dependencies from configured repositories without changing them.
# The station's APT local-DEB command-line path crashes; use a temporary indexed repo.
repo=$(mktemp -d /var/tmp/owrx-bundle.XXXXXXXX)
trap 'rm -rf -- "$repo"' EXIT
chmod 755 "$repo"
mkdir -p "$repo/packages" "$repo/lists/partial"
chmod 755 "$repo/packages" "$repo/lists"
cp -- Packages "$repo/Packages"
chmod 644 "$repo/Packages"
files=()
requests=()
satdump_main=
satdump_version=
satdump_data_version=
satdump_downgrade=false
allow_downgrades=()
while IFS= read -r file; do
    pkg=$(dpkg-deb -f "$file" Package)
    ver=$(dpkg-deb -f "$file" Version)
    install -m 644 -- "$file" "$repo/packages/$(basename -- "$file")"
    metadata=$(dpkg-query -W -f='${db:Status-Abbrev} ${Version}' "$pkg" 2>/dev/null || true)
    read -r status installed <<<"$metadata"
    # SatDump is an ABI-matched pair, not two independently retainable packages.
    case "$pkg" in
        satdump|satdump-data)
            if [[ $pkg == satdump ]]; then
                satdump_main=$file
                satdump_version=$ver
            else
                satdump_data_version=$ver
            fi
            if [[ -n $installed ]] && dpkg --compare-versions "$installed" gt "$ver"; then
                printf 'Migrating %s from %s to verified bundle version %s\n' "$pkg" "$installed" "$ver"
                allow_downgrades=(--allow-downgrades)
                [[ $pkg != satdump ]] || satdump_downgrade=true
            fi
            files+=("$file")
            requests+=("$pkg=$ver")
            continue
            ;;
    esac
    # A fully installed held package that satisfies the bundle is not an
    # install request. Keep its current version and administrator's hold.
    if [[ $status == hi && -n $installed ]] && dpkg --compare-versions "$installed" ge "$ver"; then
        printf 'Retaining held installed %s: %s (bundle minimum %s)\n' "$pkg" "$installed" "$ver"
        continue
    fi
    if [[ -n $installed ]] && dpkg --compare-versions "$installed" gt "$ver"; then
        printf 'Retaining newer installed %s: %s > %s\n' "$pkg" "$installed" "$ver"
        requests+=("$pkg=$installed")
    else
        files+=("$file")
        requests+=("$pkg=$ver")
    fi
done < <(/usr/bin/python3 -c 'import json; print("\n".join(x["file"] for x in json.load(open("manifest.json"))["packages"].values()))')
if [[ -n $satdump_version || -n $satdump_data_version ]]; then
    [[ -n $satdump_version && $satdump_version == "$satdump_data_version" ]] || { echo "SatDump bundle must contain a matching main/data pair" >&2; exit 1; }
fi
printf 'deb [trusted=yes] file:%s ./\n' "$repo" >"$repo/sources.list"
if [[ -f /etc/apt/sources.list ]]; then
    cat /etc/apt/sources.list >>"$repo/sources.list"
    printf '\n' >>"$repo/sources.list"
fi
export DEBIAN_FRONTEND=noninteractive LC_ALL=C
apt=(apt-get -o "Dir::Etc::sourcelist=$repo/sources.list" -o "Dir::State::lists=$repo/lists" -o Dir::Cache::pkgcache= -o Dir::Cache::srcpkgcache=)
"${apt[@]}" update
# Resolve all requested versions and missing dependencies before touching packages.
options=(--no-remove --no-install-recommends --fix-broken "${allow_downgrades[@]}")
if "${apt[@]}" -s "${options[@]}" install "${requests[@]}" >"$repo/simulation.log" 2>&1; then
    cat "$repo/simulation.log"
    if $satdump_downgrade; then
        # 2.0 Alpha owns headers moved to 1.2.2 satdump-data. Release them
        # with the main DEB first; never force-overwrite another package.
        dpkg --force-confold --unpack "$satdump_main"
        "${apt[@]}" -s "${options[@]}" install "${requests[@]}"
    fi
    "${apt[@]}" -y "${options[@]}" -o Dpkg::Options::=--force-confold install "${requests[@]}"
else
    rc=$?
    cat "$repo/simulation.log" >&2
    # Only fall back for the observed parser/cache failure, not dependency conflicts.
    if ((rc == 139 || rc == 134)) || grep -Eiq 'cache file.*corrupt|hash sum mismatch|segmentation fault' "$repo/simulation.log"; then
        echo "APT cache/parser failure; using the station-verified dpkg path." >&2
        if $satdump_downgrade; then
            dpkg --force-confold --unpack "$satdump_main"
        fi
        if ((${#files[@]})); then
            dpkg --force-confold --unpack "${files[@]}"
        fi
        apt-get update
        apt-get -y --no-remove --no-install-recommends -o Dpkg::Options::=--force-confold --fix-broken install
    else
        exit "$rc"
    fi
fi
dpkg --force-confold --configure -a
apt-get check
audit=$(dpkg --audit)
[[ -z $audit ]] || { printf '%s\n' "$audit"; exit 1; }
if [[ -n $satdump_version ]]; then
    for pkg in satdump satdump-data; do
        [[ $(dpkg-query -W -f='${Version}' "$pkg") == "$satdump_version" ]] || { echo "Unexpected installed version of $pkg" >&2; exit 1; }
    done
fi
/usr/bin/python3 -c 'from pycsdr.modules import csdr_version, version, Buffer; print("CSDR embedded version:", csdr_version, "PyCSDR embedded version:", version)'
# Configure the software AMBE provider idempotently without replacing other devices.
codecconf=/etc/codecserver/codecserver.conf
if ! grep -Eq '^[[:space:]]*driver[[:space:]]*=[[:space:]]*softmbe[[:space:]]*$' "$codecconf"; then
    if grep -Eq '^[[:space:]]*\[device:softmbe\]' "$codecconf"; then
        echo "Existing softmbe section needs review; not overwriting it." >&2
    else
        cp -a -- "$codecconf" "$codecconf.pre-advanced-test5"
        printf '\n[device:softmbe]\ndriver=softmbe\n' >>"$codecconf"
    fi
fi
if [[ $packages_only == --packages-only ]]; then
    echo "Package migration complete; service restart and runtime verification not performed."
    exit 0
fi
systemctl daemon-reload
systemctl enable codecserver
systemctl restart codecserver
systemctl is-active --quiet codecserver
# No old or new configuration files are deleted.
systemctl restart openwebrx
systemctl is-active --quiet openwebrx
/usr/bin/python3 verify_station.py manifest.json
