#!/bin/bash
set -euo pipefail
here=$(dirname "$(realpath "$0")")
rev=a63c3a8ebfda912c4a1ed52c003ed4c94224dbee
git init -q onair
git -C onair fetch --depth=1 https://github.com/denoflore/onair.git "$rev"
git -C onair checkout --detach FETCH_HEAD
test "$(git -C onair rev-parse HEAD)" = "$rev"
bash "$here/build.sh" onair "${1:-}"
bash "$here/codecs.sh"
doc=pkg/usr/share/doc/openwebrx-dtmb
mkdir -p "$doc" pkg/DEBIAN
install -Dm755 openwebrx-dtmb pkg/usr/bin/openwebrx-dtmb
cp onair/LICENSE "$doc/copyright"
cp "$here"/{si.patch,centre.patch,receiver.cpp,matrix.cpp,replay.cpp,multiplex.sh,build.sh,package.sh,llr_test.cpp,check_ts.py,threshold.py,performance.py,experimental_demod.py} "$doc/"
git -C onair archive --format=tar.gz -o "../$doc/onair-source.tar.gz" HEAD core rust tests/dtmb tests/real/test_real_dtmb.cpp tests/common tests/data/dtmb LICENSE
cat > pkg/DEBIAN/control <<CONTROL
Package: openwebrx-dtmb
Version: 2.3.0~dev1-1
Architecture: $(dpkg --print-architecture)
Maintainer: OpenWebRX-Advanced contributors
Depends: libc6, libstdc++6, libgcc-s1, ffmpeg, $(ldd pkg/usr/lib/openwebrx/dtmb/ffmpeg | sed -n 's@.*libx264\.so\.\([0-9]*\) .*@libx264-\1@p' | head -1)
Description: OnAir DTMB receiver for OpenWebRX-Advanced
CONTROL
dpkg-deb --root-owner-group --build pkg openwebrx-dtmb.deb
