# Observation API v1 (development)

This first implementation creates an independent receive-only channel on the selected active SDR profile. It never retunes shared hardware; channel requests outside the active source spectrum fail with a clear error. The same capture engine serves browser-local recordings, external ws/wss subscribers, and server-side background recordings. Browser AF MP3 recording remains unchanged. Independent AF supports AM/NFM/USB/LSB/SAM/CW. It can snapshot IF/AF enhancement, notch, native audio AGC profile/custom parameters and SAM carrier tracking; receiver-default AGC follows source configuration. This is a separate demodulator, not a bit-exact existing-client tap. Independent WFM (mono) and BCFM (stereo) use a 192 kHz IF and a requested 32–48 kHz audio output. Other digital demodulators remain independent-channel future work. The current-client PCM button records the decoded receiver audio before browser resampling/volume, including digital voice or stereo when already decoded by that receiver; it is not a bit-exact server tap if ADPCM is enabled.

## Enable

Set a strong private OWRX_OBSERVATION_TOKEN in the service environment (e.g. a root-owned systemd EnvironmentFile). Optional OWRX_OBSERVATION_MAX_JOBS (2), OWRX_OBSERVATION_MAX_BYTES (1073741824 per capture), OWRX_OBSERVATION_RESERVE_BYTES (536870912 free disk reserve). These are configurable resource budgets for persistent disk and native reader usage. Use HTTPS/WSS on a remote station. Tokens are never URL parameters. No change to ordinary public reception or original magic-key permissions.

## API

- GET /api/v1/observation: protocol/capabilities, active source IDs, center and rate, job statuses, completed files.
- POST /api/v1/observation: independent background recording, body e.g. {"source_id":"your-source-id","kind":"if","frequency":14074000,"sample_rate":12000,"low_cut":-3000,"high_cut":3000,"duration":60}. Optional mode (AF), container (WAV or SigMF), max_bytes, dsp snapshot. Duration=0 means manual stop or byte limit. IQ uses actual source center/rate. AF defaults to WAV; IQ/IF SigMF.
- DELETE /api/v1/observation/jobs/<id>: stop.
- GET /api/v1/observation/files/<filename>: download a completed file.
- DELETE /api/v1/observation/recordings/<id>: delete completed recording pair.
- All HTTP calls require Authorization: Bearer <token>.
- WS /ws/observation/: first text message {"type":"start","token":"...","request":{...same body...}}. Server text started includes descriptor (protocol, kind, datatype, rate, frequency, source ID, mode, channels and host timestamp basis). Binary header network byte order: 4 bytes OWS1, uint64 sequence, uint64 sample_start, uint32 sample_count, followed by little-endian interleaved CF32 IQ/IF or signed int16 AF, interleaved for stereo. For AF, sample_count counts simultaneous audio frames, and bytes per frame are 2*channels. Header is 24 bytes. Stop/status JSON supported. Ended contains reason, sample count, files. A full queue terminates the observation with backpressure rather than silently dropping frames. Recordings are separate from public file storage. Job status is in-memory; completed recordings persist, not automatic job recovery after server restart.

SigMF uses core:version 1.2.5, datatype, sample_rate, capture sample_start, frequency for IQ/IF and UTC host-observation datetime; not GPS hardware timestamps. AF RF frequency is provenance, not an AF center frequency. See https://sigmf.org/. Native source ring overrun is not independently observable in this first implementation; contiguous observation sequence does not certify lossless RF sampling. Stop/restart on source profile or center/rate change; no artificial padding. No RF absolute power calibration.

## Browser controls

Observation / recording uses the selected capture preset and current tuned channel. Local record opens the dedicated stream and stores up to the selected MiB limit in browser memory. Stop finalizes the recording and enables WAV or the two SigMF downloads. Background record runs on the server and persists after page closure; Refresh retrieves jobs and recordings. The token field is not persisted. Server download uses a browser Blob; use external authenticated HTTP clients for very large files. Existing listening MP3 recorder is unchanged.

## Normalized analyzer (optional)

For IQ/IF requests send analysis: {"fft_size":4096,"window":"hann","fps":5,"vbw_hz":0.5,"include_bins":true}, and stream_samples:false for measurement-only WS. The spectrum frames use two-sided shifted PSD (dBFS/Hz, normalized complex magnitude 1 = 0 dBFS), coherent-gain-corrected peak, actual bin spacing, ENBW RBW, sample-clocked frame cadence, first-order discrete power VBW, integrated channel power, median PSD and 99% occupied bandwidth. Optional channel_low/channel_high in Hz relative to the acquisition center; default full band. Actual frame rate may be lower than requested for long FFTs, and VBW must fit actual Nyquist. No RF dBm or hardware timestamp claims. Existing waterfall scale unchanged. FFT size limit 65536 and frame rate 30 Hz bound optional JSON/CPU cost; omit include_bins for stats-only external consumers.

Current PCM WAV is local-only, uses the listening receiver connection rather than an independent channel, and does not require an observation token. It stops on sample-rate/channel-count changes or duration/byte limit; tuning and mode changes without a format change can appear in the same listening recording. It does not change the existing MP3 recording path.

A disconnected listening receiver finalizes the local current PCM recording as partial; it does not splice samples across reconnect.

Independent AF also accepts DMR/D-Star/YSF/NXDN/P25/M17/FreeDV/RADE/TETRA when the corresponding installed decoder is available. The shared factory uses each native fixed IF and 8 kHz decoded audio rate, resampling to requested 8–48 kHz. These modes retain native demodulator AGC and do not apply analog AFC. Decoder availability and codec errors are reported per observation. The capability list describes supported modes, not proof that each optional decoder is installed. DRM remains unchanged.

Exact current IF/PCM: choose IF or AF and the Exact current IF/PCM button. An opaque receiver capability sent over the listening websocket identifies only that graph; the separate observation websocket still requires the configured observation token. IF is the selector output (after AFC/filter/squelch); PCM is the converter output before optional ADPCM. A bounded nonblocking tap copies forwarded bytes, with no second demodulator and no browser decoding. Retune, source/format/DSP reconfiguration and disconnect terminate the stream; an overloaded tap fails rather than blocking the listening chain. The descriptor supplied by the server is authoritative. This path is foreground only; independent server capture remains separate.

The current receiver tap now also rejects a capture if the graph generation changed between capability resolution and attachment. The broadcast FM fixture uses the 19 kHz/38 kHz phase convention in 47 CFR 73.322; stereo separation threshold is unchanged.

Native integration now includes a 120-second paced 192 ksample/s complex IF loopback TCP WebSocket capture alongside 48 kHz WAV recording and real TCP remote control request/ack correlation. The source is a synthetic TapHub, not an RF device. Payload sequence and bytes, file length, and cleanup are asserted. ReceiverControls also exposes sync_next, afc_toggle and exact_tap actions through the shared Keyboard/HID/Serial/remote registry. A PCM native transfer test checks exact bytes; physical controllers and WAN are not covered by this test.

## Server-owned station controls

General Settings now owns action mappings (JSON), HID/serial enables, baud rate, external controller token and observation API token. Listening pages receive only nonsecret policy/mappings and an optional revocable per-connection observation ticket; the latter is issued only if the administrator explicitly enables shared observation access for listening browsers. The existing external token APIs remain compatible (environment variables take precedence). Remote receiver registration and correlated results use the already-connected listening websocket. There is no controller secret or token input on the receiver page. Browser-local HID and serial use previously granted permissions automatically; first grant must still be confirmed in the browser, as required by WebHID/Web Serial. The permission button is not a device configuration form. Serial automatic attachment requires exactly one granted port. Device mappings are centrally configured rather than learned/saved in browser storage. No physical device permission is silently acquired.

Server-connected physical devices can alternatively be configured in General Settings → Server-connected devices (JSON): e.g. `[{"type":"serial","path":"/dev/serial/by-id/your-device","baud":115200}]` or `[{"type":"hid","path":"/dev/hidraw0","vendor_id":1234,"product_id":5678,"numbered_reports":true}]`. Linux reads directly using nonblocking termios/hidraw; mappings use the same keys as the browser adapters. No browser hardware grant is needed. The service account needs permission on the device node. A single eligible receiver is auto-selected, or set the target client address; ambiguous multi-client selection does not broadcast control actions. Disconnect/reconnect is handled by the device reader. Pseudo-terminal transport is covered by automated tests, while actual HID and SDR hardware still require station validation.

Hidraw device opens additionally verify the actual Linux HID vendor/product identity against the configured values; a different device receiving the same numbered node is not bound to the old mapping.


### Optional sample-aligned gain metadata

For a measured IQ adapter, a JSON event with type=gain_metadata precedes each
OWS1 binary frame when stream_samples is enabled. It contains sample_start,
sample_count, epoch, and spans (each sample_start, sample_count, gain_db,
settled). All indices are relative to the observation's first sample. An empty
spans array denotes unavailable gain, not zero gain. A stream epoch change
terminates the capture. Existing byte-only adapters send no such event and
the binary protocol remains version 1. Analysis-only sessions receive
spectrum frames with optional corrected peak_rf_hz, psd_dbm_hz_estimate,
rf_estimate_valid and rf_estimate_reason. An absolute reference is required
for dBm; a gain event alone is insufficient. Raw recordings remain unmodified.
Server and browser SigMF metadata retain the supplied RF reference and
capture-relative gain intervals using the optional owrx extension version
1.0.0. Adjacent equal gain/validity/epoch intervals are merged. Unavailable
gain has no owrx:gain_db field and owrx:gain_settled=false. An interval
with a gain value but settled=false is not eligible for RF compensation.
Metadata covers only recorded samples, including the truncated final block.
The extension describes reference provenance, not proof of calibration.
