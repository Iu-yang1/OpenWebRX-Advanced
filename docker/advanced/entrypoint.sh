#!/usr/bin/env bash
set -euo pipefail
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
