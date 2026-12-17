# DTMB TV and radio

Use matching openwebrx and openwebrx-dtmb packages from the same build. The
second package includes a private FFmpeg and ffprobe in
`/usr/lib/openwebrx/dtmb`. The ordinary FFmpeg stays on PATH. No global
library search paths, service overrides or regional presets are required.

Select DTMB and scan a locked signal. Check the SID and PID labels and choose
an audio language. A gray Video lamp with a lit Audio lamp indicates radio or
fallback audio. The first play can be muted by the browser. Use the speaker
control to unmute. Scrambling is detected from the TS payload flags. Clear
tracks can play independently. No conditional access decoder is included.

AVS+ is identified by profile 0x48 in a video sequence header. A short sample
without the header can still read cavs and use the private decoder. DRA is
recognized via the DRA1 registration descriptor. Unknown private data is not
automatically treated as audio. The private build uses software H.264 encoding.
Other services retain the system encoder preference.

## Diagnosis

Run these checks as the service user. The probe needs a packet-aligned recording
from Server TS. Replace the example ID with the SID shown by Scan channel.

```sh
bin=/usr/lib/openwebrx/dtmb
"$bin/ffmpeg" -hide_banner -decoders | grep -E 'cavs|libdra'
"$bin/ffprobe" -v error -show_programs -of json -f mpegts -i pipe:0 < sample.ts
"$bin/ffmpeg" -v warning -f mpegts -i pipe:0 -map 0:p:201:v:0 -map '0:p:201:a:0?' \
  -c:v libx264 -c:a aac -t 5 -movflags frag_keyframe+empty_moov -f mp4 pipe:1 < sample.ts > check.mp4
ffprobe -v error -count_frames -show_streams check.mp4
```

The synthetic AVS+ intra frames and silent stereo DRA packets in
`integration/dtmb_broadcast.py` exercise the codecs independently of RF.
They do not model interlaced motion, multichannel audio or RF errors.
For rollback reinstall both previous packages and restart openwebrx. No
configuration migration is required.
