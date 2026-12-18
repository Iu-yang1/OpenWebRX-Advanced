#!/bin/bash
set -euo pipefail
root=$PWD/pkg
doc=$root/usr/share/doc/openwebrx-dtmb/codecs
bin=$root/usr/lib/openwebrx/dtmb
mkdir -p "$doc" "$bin"
cp "$0" "$doc/build-codecs.sh"
fetch() {
    git init -q "$1"
    git -C "$1" fetch -q --depth=1 "https://github.com/$2.git" "$3"
    git -C "$1" checkout -q --detach FETCH_HEAD
    test "$(git -C "$1" rev-parse HEAD)" = "$3"
}
fetch davs2 pkuvcl/davs2 b41cf117452e2d73d827f02d3e30aa20f1c721ac
fetch uavs3d uavs3/uavs3d 0e20d2c291853f196c68922a264bcd8471d75b68
prefix=$PWD/avs-libs
for lib in davs2 uavs3d; do
    git -C "$lib" update-ref refs/remotes/origin/master HEAD
    git -C "$lib" archive --format=tar.gz -o "$doc/$lib.tar.gz" HEAD
    cp "$lib/COPYING" "$doc/$lib-COPYING"
done
(cd davs2/build/linux && ./configure --prefix="$prefix" --enable-pic &&
    make -j"$(nproc)" install-lib-static)
(cd uavs3d && CMAKE_POLICY_VERSION_MINIMUM=3.5 cmake -S . -B local-build -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_INSTALL_PREFIX="$prefix" -DBUILD_SHARED_LIBS=OFF -DCOMPILE_10BIT=ON &&
    cmake --build local-build --target uavs3d -j"$(nproc)" && cmake --install local-build)
export PKG_CONFIG_PATH="$prefix/lib/pkgconfig"
fetch codec-patch maliwen2015/ffmpeg_cavs_dra eb94ceb887b47b6ecfbda9da43273dd65246df1e
fetch ffmpeg-src FFmpeg/FFmpeg f893221c8d89cb798b829bebe71d55e1a3f242fd
cp codec-patch/LICENSE "$doc/MIT-cavs-dra"
cp codec-patch/ffmpeg-7.1.2_cavs_dra.patch "$doc/"
cd ffmpeg-src
git archive --format=tar.gz -o "$doc/ffmpeg-7.1.2.tar.gz" HEAD
cp COPYING.GPLv2 LICENSE.md "$doc/"
# Upstream libcavs.c hunk declares two lines more than supplied.
sed "s/+1,18562 /+1,18560 /" "$doc/ffmpeg-7.1.2_cavs_dra.patch" | patch -p2
# Preserve upstream H264_SEI dependencies.
sed -i '/^OBJS-$(CONFIG_H264_SEI) .*h2645_sei.o$/s/$/ aom_film_grain.o/' libavcodec/Makefile
./configure --extra-cflags="-std=gnu11" --disable-everything --disable-autodetect --disable-network --disable-doc --disable-debug \
    --enable-gpl --enable-libx264 --enable-libdavs2 --enable-libuavs3d --extra-libs=-lstdc++ --enable-protocol=pipe --enable-demuxer=mpegts \
    --enable-parser=avs2,avs3,mpeg4video,cavsvideo,mpegaudio,mpegvideo,h264,hevc,aac,ac3,aac_latm \
    --enable-bsf=aac_adtstoasc --enable-decoder=libdavs2,libuavs3d,mp1,mpeg1video,mpeg4,cavs,libdra,mp2,mp3,aac,aac_latm,ac3,eac3,mpeg2video,h264,hevc \
    --enable-encoder=libx264,aac --enable-muxer=mp4 --enable-filter=scale,aresample,format,aformat
make -j"$(nproc)" ffmpeg ffprobe
install -m755 ffmpeg ffprobe "$bin/"
./ffmpeg -hide_banner -decoders > decoders.txt
grep 'Guangdian' decoders.txt
grep 'libdra' decoders.txt
for decoder in libdavs2 libuavs3d; do
    grep -w "$decoder" decoders.txt
done
install -m644 decoders.txt "$doc/"
