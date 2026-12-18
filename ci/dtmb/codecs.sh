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
    --enable-gpl --enable-libx264 --enable-protocol=pipe --enable-demuxer=mpegts \
    --enable-parser=cavsvideo,mpegaudio,mpegvideo,h264,hevc,aac,ac3,aac_latm \
    --enable-decoder=cavs,libdra,mp2,mp3,aac,aac_latm,ac3,eac3,mpeg2video,h264,hevc \
    --enable-encoder=libx264,aac --enable-muxer=mp4 --enable-filter=scale,aresample,format,aformat
make -j"$(nproc)" ffmpeg ffprobe
install -m755 ffmpeg ffprobe "$bin/"
./ffmpeg -hide_banner -decoders > decoders.txt
grep 'Guangdian' decoders.txt
grep 'libdra' decoders.txt
