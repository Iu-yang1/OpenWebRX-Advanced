#!/bin/bash
# Disposable Ubuntu 26.04 CI container, never the live station.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
export DEBFULLNAME=OpenWebRX-Advanced DEBEMAIL=opensource@example.invalid
export DEB_BUILD_OPTIONS=parallel=2
version='1.2.2+gb79af48-2'
root="$(cd "$(dirname "$0")/../.." && pwd)"
out="$root/satdump-dist"
mkdir -p "$out"
# Use the signed Ubuntu source index corresponding to the binary repository.
sed -E 's/^Types: deb$/Types: deb deb-src/' /etc/apt/sources.list.d/ubuntu.sources > /tmp/ubuntu-satdump.sources
cp /tmp/ubuntu-satdump.sources /etc/apt/sources.list.d/ubuntu.sources
apt-get update
apt-get install -y --no-install-recommends build-essential devscripts quilt python3 pkg-config
apt-get build-dep -y "satdump=$version"
work="$(mktemp -d)"
cd "$work"
apt-get source "satdump=$version"
cd satdump-*/
test "$(dpkg-parsechangelog -S Version)" = "$version"
export QUILT_PATCHES=debian/patches
quilt new openwebrx-offline-exit-status.patch
quilt add src-cli/offline.cpp
python3 "$root/ci/native-decoders/satdump_cli.py" "$PWD"
quilt refresh
cp debian/patches/openwebrx-offline-exit-status.patch "$out/"
quilt new openwebrx-live-pipe-eof.patch
quilt add src-core/common/dsp/io/baseband_interface.h src-core/common/dsp_source_sink/file_source.cpp
python3 "$root/ci/native-decoders/satdump_pipe.py" "$PWD"
quilt refresh
cp debian/patches/openwebrx-live-pipe-eof.patch "$out/"
quilt new openwebrx-file-drain.patch
quilt add src-core/common/dsp/buffer.h src-core/common/dsp/block.h src-core/common/dsp/io/file_source.h src-core/common/dsp/io/file_source.cpp plugins/analog_support/noaa_apt/module_noaa_apt_decoder.cpp plugins/analog_support/noaa_apt/module_noaa_apt_demod.cpp src-core/modules/demod/module_psk_demod.cpp
python3 "$root/ci/native-decoders/satdump_drain.py" "$PWD"
quilt refresh
cp debian/patches/openwebrx-file-drain.patch "$out/"
g++ -std=c++17 -pthread -I src-core "$root/ci/native-decoders/satdump_stream_test.cpp" $(pkg-config --cflags --libs volk) -o /tmp/satdump-stream-test
timeout 15 /tmp/satdump-stream-test
quilt new openwebrx-meteor-legacy-resync.patch
quilt add plugins/meteor_support/meteor/module_meteor_lrpt_decoder.cpp
python3 "$root/ci/native-decoders/satdump_meteor_legacy.py" "$PWD"
quilt refresh
cp debian/patches/openwebrx-meteor-legacy-resync.patch "$out/"
dch --newversion "$version+owrx4" --distribution resolute "Recover legacy LRPT after rejected synchronization candidates and reject partial frames."
dpkg-buildpackage -b -us -uc -j2
cd "$work"
cp satdump_*_amd64.deb satdump-data_*_all.deb "$out/"
cd "$out"
sha256sum *.deb *.patch > SHA256SUMS
