#!/usr/bin/env bash
set -euo pipefail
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
