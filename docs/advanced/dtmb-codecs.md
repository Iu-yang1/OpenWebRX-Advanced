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

## 2.3 development receiver

The normal receiver uses OnAir a63c3a8 with SI selection applied before
binding the current frame body. The pre-fix C=1 PN595 SI 12 test skipped
two packets on acquisition at both channel widths. The test uses numbered
TS packets, verifies their payloads and rejects discontinuities from the first
correct packet through flush. The matrix covers the generator's 22 SI values
for six carrier/header/phase settings at each width. Independent standard
conformance and real transmitter coverage remain open.

Run `bash ci/dtmb/build.sh /path/to/onair test` from a clean scratch directory
using the absolute script path. Use `./matrix 8` and `./matrix 6` for CSV output.
For a long synthetic run use `./test_longrun 86400` (signal seconds).
Timing a continuous RF source separately is necessary to establish real-time
throughput. The GPU test prints SKIPPED without an available backend.

The sweep sends identical samples to the native core, the SI and centre fixes, the previous
centre patch and the experimental estimator. The profile labels describe
synthetic settings. They contain no off-air recording of the named channel.
The threshold report shows the lowest sampled C/N with packets and zero
bad, dropped or skipped codewords through all higher points. One realization
cannot establish a statistical threshold. Use multiple recordings and seeds
before drawing a field sensitivity conclusion. Inspect actual backend and load
when comparing results. A GPU request can execute on the CPU.

The Web player requests remux for progressive 8-bit AVC up to level 4.1 and
mono/stereo AAC-LC. Other tracks transcode independently. Unsupported browser
MIME types and decode failures retry with transcoding. The mux remains alive
for six seconds after its last subscriber leaves. A stalled encoder is killed
after 30 seconds without output. No environment changes or data migrations
are required. To roll back, reinstall the previous application and receiver
packages together, or restore the previous image with the same volumes.

Private decoder builds include davs2 and uavs3d, plus the AVS+ and DRA patch.
Check decoders.txt in the package documentation for the compiled inventory.
AVS2, AVS3, AVS1, HE-AAC v1/v2 and Layer I require independent playback
samples. Do not infer broadcast compliance from the inventory.

### 546 MHz acquisition regression

Run `python3 ci/dtmb/field_replay.py CAPTURE_DIR ./openwebrx-dtmb` against the
unpacked capture directory. The default check requires aligned packets and TS
lock. Use `--tracking-only` for the separate centre-retention check. Keep the
recording local.

A three-second RSP1 CF32 recording at 10 MS/s identified PN945, C=3780,
16QAM 0.8 IL2. The unmodified reference and dev1 moved the mixer about
102.5 kHz after failed LDPC and mirror probes. Reapplying centre.patch
after si.patch preserves the SI-confirmed tuning until reconfiguration.
This resolves the secondary loss of tuning. The initial FEC failure remains
reproducible even with the previous estimator and the correct centre.
