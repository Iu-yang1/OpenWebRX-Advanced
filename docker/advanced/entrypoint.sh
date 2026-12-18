#!/usr/bin/env bash
set -euo pipefail
# Repair only the station data tree, never USB nodes or host configuration.
# Re-run on every start so old bind mounts and changed image UIDs work.
if [[ $(id -u) == 0 ]]; then
    if [[ ${1:-} == openwebrx && $# == 1 ]]; then
        data=$(python3 -c 'from owrx.config.core import CoreConfig; CoreConfig.load(); print(CoreConfig.sharedConfig.get("core", "data_directory"))')
        if [[ "$data" == /var/lib/openwebrx ]]; then
            find "$data" -xdev ! -type l -exec chown --no-dereference openwebrx:openwebrx {} +
            chmod u+rwx "$data"
            if [[ -f "$data/users.json" && ! -L "$data/users.json" ]]; then
                chmod 600 "$data/users.json"
            fi
        fi
    fi
    # Keep Compose group_add as well as the radio groups from /etc/group.
    groups=$( { id -G openwebrx; id -G; } | tr ' ' '\n' | grep -v '^0if [[ ${1:-} == openwebrx && $# == 1 && -n ${OWRX_PUBLISHED_HOST:-} ]]; then
    echo "Compose host mapping: ${OWRX_PUBLISHED_HOST}:${OWRX_PUBLISHED_PORT} -> container 8073/tcp"
    if [[ $OWRX_PUBLISHED_HOST == 127.0.0.1 ]]; then
        echo "Host-only access. For LAN access set OWRX_BIND to the host LAN IP in .env and run docker compose up -d."
    fi
fi
# Start the local software voice decoder before feature discovery in the receiver.
if [[ ${1:-} == openwebrx && $# == 1 && -f /usr/share/openwebrx-advanced/local-codec ]]; then
    codecserver &
    codec_pid=$!
    for ((i=0; i<30; i++)); do
        if python3 -c 'from digiham.modules import MbeSynthesizer; assert MbeSynthesizer.hasAmbe("")' 2>/dev/null; then
            exec "$@"
        fi
        kill -0 "$codec_pid" || { echo "Codecserver exited during startup" >&2; exit 1; }
        sleep 1
    done
    echo "Local AMBE provider did not become ready" >&2
    exit 1
fi
exec "$@"
 | sort -nu | paste -sd, -)
    exec setpriv --reuid=openwebrx --regid=openwebrx --groups="$groups" -- "$0" "$@"
fi
if [[ ${1:-} == openwebrx && $# == 1 && -n ${OWRX_PUBLISHED_HOST:-} ]]; then
    echo "Compose host mapping: ${OWRX_PUBLISHED_HOST}:${OWRX_PUBLISHED_PORT} -> container 8073/tcp"
    if [[ $OWRX_PUBLISHED_HOST == 127.0.0.1 ]]; then
        echo "Host-only access. For LAN access set OWRX_BIND to the host LAN IP in .env and run docker compose up -d."
    fi
fi
# Start the local software voice decoder before feature discovery in the receiver.
if [[ ${1:-} == openwebrx && $# == 1 && -f /usr/share/openwebrx-advanced/local-codec ]]; then
    codecserver &
    codec_pid=$!
    for ((i=0; i<30; i++)); do
        if python3 -c 'from digiham.modules import MbeSynthesizer; assert MbeSynthesizer.hasAmbe("")' 2>/dev/null; then
            exec "$@"
        fi
        kill -0 "$codec_pid" || { echo "Codecserver exited during startup" >&2; exit 1; }
        sleep 1
    done
    echo "Local AMBE provider did not become ready" >&2
    exit 1
fi
exec "$@"
