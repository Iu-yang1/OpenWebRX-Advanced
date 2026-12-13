# OpenWebRX-Advanced: spectrum, waterfall and DSP baseline audit

Date: 2026-12-13. Baseline: `9bfc9212f51c2f6088052a2f114c8e34da4dc908` (upstream master).
Scope: static source review of the main FFT path, WebSocket transport, browser rendering, and receiver DSP controls. Native pycsdr/csdr internals and third-party plugins are outside this first pass. The station operator confirmed the TCP_NODELAY fix on the deployed OpenWebRX+; this branch still requires its own runtime acceptance.

## P0: confirmed transport correction

`owrx/websocket.py`: WebSocketConnection.__init__ now enables TCP_NODELAY on the accepted TCP socket. The previous implementation used 1024-byte chunks and select before every write. Keep framing, send lock, timeout, compression and chunk size unchanged for the first regression baseline.

Station evidence (16384-bin uncompressed FFT, 30 FPS): browser waterfall update P95 was 66.20 ms on HTTPS vs 40.80 ms on HTTP; intervals below 5 ms were 292/898 vs 3/897. Server capture indicated batching already on the proxy upstream connection. The operator confirmed smooth spectrum after enabling TCP_NODELAY. The exact contribution of delayed ACK, Nagle and TCP auto-corking was not independently isolated. Do not publish post-fix numerical metrics without remeasurement.

## Source paths

- FFT: `owrx/fft.py` SpectrumThread -> `csdr/chain/fft.py` FftChain (FFT, LogPower/LogAveragePower, FftSwap, optional FftAdpcm) -> `owrx/source/__init__.py` writeSpectrumData -> `owrx/connection.py` write_spectrum_data -> per-client mp_send -> WebSocket send.
- Browser: `htdocs/openwebrx.js` on_ws_recv binary type 1 -> Float32/ADPCM decode -> waterfall_add, spectrum.update, scanner.update, monitorLevels. Spectrum.draw runs on its own 150 ms interval.
- DSP: `htdocs/lib/Demodulator.js` set/send -> dspcontrol JSON -> `owrx/connection.py` handleTextMessage -> `owrx/dsp.py` DspManager.setProperties/localProps -> wired ClientDemodulatorChain -> `csdr/chain/selector.py` frequency shift/decimation/bandpass/squelch -> mode-specific demodulator -> `csdr/chain/clientaudio.py` conversion/NR/resampling/compression -> client audio. Device gain is a distinct source-level control (sdrplay.py, soapy.py, connector.py), not per-client DSP gain.

## Findings and next work

| Priority | Evidence at baseline | Consequence and proposed validation |
|---|---|---|
| P0 | websocket.py _sendBytes: 1024-byte writes, select per chunk, lock held through frame; partial write closes connection | ~65 select/write pairs per 16384-bin binary frame, roughly 1950 pairs/s/client at 30 FPS. Benchmark whole-frame memoryview/send loop with correct partial-write and nonblocking TLS handling; preserve framing/order and timeout semantics. |
| P0 | websocket.py send: text header length uses len(str), not UTF-8 byte length | Non-ASCII direct string frames can have an invalid payload length. JSON dict uses default ASCII escaping, so this is not necessarily triggered by normal control messages. Add Unicode framing test before fix. |
| P0 | connection.py Client: Queue(100), mp_send closes on Full; audio sends directly, both paths share WebSocket send lock | Slow client can build stale FFT backlog or disconnect; separate control/audio and FFT policy, instrument queue depth/age, never silently drop control/audio; validate per-client isolation. |
| P0 | fft.py _setCompression starts a pump thread; stopDsp stops DSP and reader without explicit join in this class; restart/stop/START callbacks and subscription lifetime need review | Potential old-generation output/config race or duplicated subscriptions during profile/format changes; test repeated switching, shutdown and reconnect. Not yet a reproduced bug. |
| P1 | Spectrum.js update uses decay /10 per incoming frame; openwebrx.js initializes interval 150 ms | Actual line display target 6.67 FPS; peak decay depends on source FPS. Replace with time-constant-based smoothing and display scheduler, preserve raw bins. |
| P1 | Spectrum.js draw selects one bin per pixel when downsampling; fillRect per column | Narrow peaks can disappear with zoom-out. Use peak-preserving reduction or user-selectable aggregation; test tones at every bin position. |
| P1 | openwebrx.js add_canvas allocates fft_size x 200 canvases, waterfall_add allocates row ImageData and transforms every active canvas per frame; Waterfall.js interpolates RGB and returns arrays per bin | 16384x200 RGBA backing store ~12.5 MiB/tile nominal, 64 KiB new pixel row per FFT, plus rendering allocations. Reuse rows, palette LUT and batched presentation; evaluate texture limits before GPU tiling. |
| P1 | openwebrx.js binary handler slice(1), ADPCM conversion loop uses input length instead of output length | Copy per frame (payload begins at unaligned offset, so Float32Array view cannot simply replace slice). ADPCM loop does extra out-of-bounds iterations; correct output bounds and compare decoded samples. |
| P1 | Waterfall.js continuous auto-range increments levels per incoming frame, slices visible bins and updates sliders each measurement | Behavior varies with FPS and can allocate/cause DOM work. Use elapsed-time smoothing, indexed min/max and throttled UI; test level step response. |
| P1 | csdr/chain/fft.py _updateParameters rounds FFT averages/block size using sample rate, FFT size, FPS and overlap | Requested FPS is a target; validate actual output frame cadence, invalid configurations and power scaling for overlap/averaging changes. |
| P2 | dsp.py validators expose NR, squelch, frequency, cuts and mode; AGC profiles inherited from source and passed into analog demodulator constructors | Per-client live AGC parameters are not in local validator list. Add capability-backed runtime controls without changing shared device settings. |
| P2 | dsp.py setProperties applies each key individually; selector.py setLowCut/setHighCut each rebuilds/sets bandpass separately | Multi-field filter change can transiently apply inconsistent cuts. Validate and apply coupled low/high values as one transaction; confirm behavior on mode switch. |
| P2 | clientaudio.py Converter adds NoiseFilter in mono path only; stereo path does not apply it | Expose capability/state explicitly, verify requested versus effective NR for modes. Do not assume all demodulators support the same DSP controls. |
| P2 | sdrplay.py maps rfgain_sel and agc_setpoint, exposes IF gain reduction as rf_gain; connector.py maps rf_gain to -g | Device gain semantics are hardware specific and shared. Keep RF/IF gain separate from AF volume and digital AGC; inspect actual driver capabilities before adding controls. |

## Acceptance plan

1. Run `python3 -m unittest test.test_websocket_tcp_nodelay -v` (real loopback accepted socket; no SDR dependencies required by the targeted test).
2. Run original unit tests and add Unicode, short-write and concurrent-frame tests before changing transport mechanics.
3. Compare direct HTTP and proxied HTTPS at 4096/8192/16384 bins, 20/30/60/120 requested FPS, none/ADPCM; foreground browser, equal frequency/zoom/window, same SDR profile. Capture actual FFT FPS, p50/p95/p99 gap, under-5-ms/over-50-ms proportions, queue age, CPU and audio underruns. Baseline target for 30 FPS: p95 <=45 ms, under-5-ms <=1%, over-50-ms <=5% (proposed, not measured post-fix).
4. Add synthetic narrow-tone and calibrated-noise vectors for peak retention, dB consistency, FFT averaging and waterfall time axis; do not synthesize measurement bins for smoothness.
5. DSP: test mode changes, coupled filter limits, gain scope, NR enable/disable and reconnect state; native backend performance and actual RSP1 operation require separate hardware acceptance.

Keep upstream protocol and package compatibility; no renderer or DSP redesign is included in this transport-fix branch. Avoid reporting an unmeasured performance improvement as a test result.
