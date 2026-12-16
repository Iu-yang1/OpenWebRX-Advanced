#!/usr/bin/env bash
set -euo pipefail
image=$1
name=owrx-image-smoke-$$
volume=$name-data
trap 'docker rm -f "$name" >/dev/null 2>&1 || true; docker volume rm "$volume" >/dev/null 2>&1 || true' EXIT
docker run --rm "$image" openwebrx --version
docker run --rm "$image" bash -ec '
    test "$(id -un)" = openwebrx
    test -x /usr/lib/openwebrx-advanced/soapy_connector_advanced
    soapy_connector --listdrivers > /tmp/drivers
    cat /tmp/drivers
    for driver in rtlsdr airspy airspyhf hackrf remote; do grep -Fx "$driver" /tmp/drivers; done
    python3 -c "from csdr.module.neural_nr import available; from csdr.module.native_dsp import backend; assert available(); assert backend() != \"numpy\""
    python3 -c "import numpy as np; from csdr.module.deepfilter_nr import DeepFilterNR; nr=DeepFilterNR(12000); y=nr.process(np.full(1200,.01,np.float32),1.); assert nr.active and nr.frames == 10 and np.isfinite(y).all(), nr.error"
'
docker volume create "$volume"
start() {
    docker run -d --name "$name" -p 127.0.0.1::8073 -v "$volume":/var/lib/openwebrx "$image"
    port=$(docker port "$name" 8073/tcp | head -n1 | cut -d: -f2)
    for ((i=0; i<90; i++)); do
        if curl -fsS "http://127.0.0.1:$port/" -o /dev/null; then return 0; fi
        if [[ $(docker inspect -f '{{.State.Running}}' "$name") != true ]]; then break; fi
        sleep 2
    done
    docker logs "$name" >&2
    return 1
}
start
if [[ $(docker image inspect -f '{{index .Config.Labels "io.openwebrx.variant"}}' "$image") == full-local ]]; then
    docker exec "$name" python3 -c 'from digiham.modules import MbeSynthesizer; assert MbeSynthesizer.hasAmbe("")'
    docker exec "$name" sh -ec 'command -v tetrarx; dpkg-query -W dxlaprs-tetra codecserver-driver-softmbe-neo libmbe-neo2'
fi
docker exec "$name" python3 -c 'import json; from pathlib import Path; p=Path("/usr/share/openwebrx-advanced/licenses"); m=json.loads((p/"packages.json").read_text()); assert m["packages"]; assert all(row["license_file"] is None or (p/row["license_file"]).is_file() for row in m["packages"])'
# Disposable credential only, validates the real CLI and persisted user state.
docker exec -e OWRX_PASSWORD=ci-only-disposable-password "$name" openwebrx admin --noninteractive adduser image-smoke
docker exec "$name" openwebrx admin hasuser image-smoke
docker stop -t 30 "$name"
docker rm "$name"
start
docker exec "$name" openwebrx admin hasuser image-smoke
docker stop -t 30 "$name"
docker logs "$name"
