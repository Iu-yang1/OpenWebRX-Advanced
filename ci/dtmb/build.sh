#!/bin/bash
# Build in a clean output directory. OnAir source is supplied by the caller.
set -euo pipefail
src=$(realpath "$1")
here=$(dirname "$(realpath "$0")")
obj=$(mktemp -d)
trap 'rm -rf "$obj"' EXIT
flags=(-std=c++20 -O3 -ffunction-sections -fdata-sections -pthread -I"$src/core/include")
sources=("$src"/core/src/dtmb/dtmb_{chain,defs,demod,fft,front,ldpc,ldpc_tables,map,rx,sync}.cpp
         "$src"/core/src/dsp/{dsp_compat,gpu_ldpc_stub}.cpp)
(cd "$obj" && g++ "${flags[@]}" -c "${sources[@]}")
link() {
    g++ "${flags[@]}" -Wl,--gc-sections "$@" "$obj"/*.o
}
link "$here/receiver.cpp" -o openwebrx-dtmb
if [[ ${2:-} == test ]]; then
    link "-DDECT2_SOURCE_DIR=\"$src\"" "$src/tests/real/test_real_dtmb.cpp" -o real
    ./real
    (cd "$obj" && g++ "${flags[@]}" -c "$src"/core/src/dtmb/dtmb_{gen,tx}.cpp)
    link "$src/tests/dtmb/test_dtmb_rx.cpp" -o synthetic
    ./synthetic
fi
