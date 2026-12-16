#!/usr/bin/env bash
set -euo pipefail
# A named volume receives the package-initialized data directory on first use.
# Bind mounts must be writable by the image's openwebrx user.
if [[ ${1:-} == openwebrx && $# == 1 && -f /usr/share/openwebrx-advanced/local-codec ]]; then
    codecserver &
fi
exec "$@"
