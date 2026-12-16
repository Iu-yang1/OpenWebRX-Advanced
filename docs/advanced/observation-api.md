# Observation API v1 (development)

This first implementation creates an independent receive-only channel on the selected active SDR profile. It never retunes shared hardware; channel requests outside the active source spectrum fail with a clear error. The same capture engine serves browser-local recordings, external ws/wss subscribers, and server-side background recordings. Browser AF MP3 recording remains unchanged. Independent AF supports AM/NFM/USB/LSB/SAM/CW. It can snapshot IF/AF enhancement, notch, native audio AGC profile/custom parameters and SAM carrier tracking; receiver-default AGC follows source configuration. This is a separate demodulator, not a bit-exact existing-client tap. Digital modes and stereo are future work.

## Enable

Set a strong private OWRX_OBSERVATION_TOKEN in the service environment (e.g. a root-owned systemd EnvironmentFile). Optional OWRX_OBSERVATION_MAX_JOBS (2), OWRX_OBSERVATION_MAX_BYTES (1073741824 per capture), OWRX_OBSERVATION_RESERVE_BYTES (536870912 free disk reserve). These are configurable resource budgets for persistent disk and native reader usage. Use HTTPS/WSS on a remote station. Tokens are never URL parameters. No change to ordinary public reception or original magic-key permissions.

## API

- GET /api/v1/observation: protocol/capabilities, active source IDs, center and rate, job statuses, completed files.
- POST /api/v1/observation: independent background recording, body e.g. {"source_id":"your-source-id","kind":"if","frequency":14074000,"sample_rate":12000,"low_cut":-3000,"high_cut":3000,"duration":60}. Optional mode (AF), container (WAV or SigMF), max_bytes, dsp snapshot. Duration=0 means manual stop or byte limit. IQ uses actual source center/rate. AF defaults to WAV; IQ/IF SigMF.
- DELETE /api/v1/observation/jobs/<id>: stop.
- GET /api/v1/observation/files/<filename>: download a completed file.
- DELETE /api/v1/observation/recordings/<id>: delete completed recording pair.
- All HTTP calls require Authorization: Bearer <token>.
- WS /ws/observation/: first text message {"type":"start","token":"...","request":{...same body...}}. Server text started includes descriptor (protocol, kind, datatype, rate, frequency, source ID, mode, channels and host timestamp basis). Binary header network byte order: 4 bytes OWS1, uint64 sequence, uint64 sample_start, uint32 sample_count, followed by little-endian interleaved CF32 IQ/IF or mono signed int16 AF. Header is 24 bytes. Stop/status JSON supported. Ended contains reason, sample count, files. A full queue terminates the observation with backpressure rather than silently dropping frames. Recordings are separate from public file storage. Job status is in-memory; completed recordings persist, not automatic job recovery after server restart.

SigMF uses core:version 1.2.5, datatype, sample_rate, capture sample_start, frequency for IQ/IF and UTC host-observation datetime; not GPS hardware timestamps. AF RF frequency is provenance, not an AF center frequency. See https://sigmf.org/. Native source ring overrun is not independently observable in this first implementation; contiguous observation sequence does not certify lossless RF sampling. Stop/restart on source profile or center/rate change; no artificial padding. No RF absolute power calibration.

## Browser controls

Observation / recording uses the selected capture preset and current tuned channel. Local record opens the dedicated stream and stores up to the selected MiB limit in browser memory. Stop finalizes the recording and enables WAV or the two SigMF downloads. Background record runs on the server and persists after page closure; Refresh retrieves jobs and recordings. The token field is not persisted. Server download uses a browser Blob; use external authenticated HTTP clients for very large files. Existing listening MP3 recorder is unchanged.

## Normalized analyzer (optional)

For IQ/IF requests send analysis: {"fft_size":4096,"window":"hann","fps":5,"vbw_hz":0.5,"include_bins":true}, and stream_samples:false for measurement-only WS. The spectrum frames use two-sided shifted PSD (dBFS/Hz, normalized complex magnitude 1 = 0 dBFS), coherent-gain-corrected peak, actual bin spacing, ENBW RBW, sample-clocked frame cadence, first-order discrete power VBW, integrated channel power, median PSD and 99% occupied bandwidth. Optional channel_low/channel_high in Hz relative to the acquisition center; default full band. Actual frame rate may be lower than requested for long FFTs, and VBW must fit actual Nyquist. No RF dBm or hardware timestamp claims. Existing waterfall scale unchanged. FFT size limit 65536 and frame rate 30 Hz bound optional JSON/CPU cost; omit include_bins for stats-only external consumers.
