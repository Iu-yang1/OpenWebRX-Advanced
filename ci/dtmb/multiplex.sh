#!/bin/bash
set -euo pipefail
ffmpeg -y -v error -f lavfi -i testsrc2=size=320x240:rate=25 \
    -f lavfi -i sine=frequency=440 -f lavfi -i sine=frequency=880 \
    -f lavfi -i smptebars=size=320x240:rate=25 -f lavfi -i sine=frequency=660 \
    -map 0 -map 1 -map 2 -map 3 -map 4 -t 3 -c:v mpeg2video -c:a mp2 -b:a 96k \
    -metadata:s:a:0 language=zho -metadata:s:a:1 language=eng -metadata:s:a:2 language=spa \
    -program title=Motion:program_num=101:st=0:st=1:st=2 \
    -program title=Bars:program_num=202:st=3:st=4 -f mpegts multi.ts
for width in 8 6; do
    ./replay "$width" < multi.ts | ./openwebrx-dtmb 10000000 0 4 0 0 > "mux$width.ts" 2> "mux$width.log"
    grep '^Lock 2' "mux$width.log" | tail -1
    grep '^metrics ' "mux$width.log" | tail -1
done
# PN945 / 16QAM / 4/5 / IL2, continuous receiver across a weak-to-clean transition.
{
    ./replay 8 9 < multi.ts
    ./replay 8 9 < multi.ts
    ./replay 8 16 < multi.ts
} | ./openwebrx-dtmb 10000000 8 0 0 0 > recovery.ts 2> recovery.log
grep 'Reacquiring DTMB' recovery.log
grep '^Lock 2' recovery.log | tail -1
ffprobe -v quiet -show_entries program=program_id -of csv recovery.ts | grep '^program,101'
# 538 MHz profile, 4QAM 3/5 IL2. Exercise the same receiver and auto worker setting.
./replay 8 13 qam4 < broadcast.ts | ./openwebrx-dtmb 10000000 8 0 0 0 > recovered-broadcast.ts 2> broadcast.log
grep '^Lock 2' broadcast.log | tail -1
ffprobe -v quiet -show_entries program=program_id -of csv recovered-broadcast.ts | grep '^program,201'
