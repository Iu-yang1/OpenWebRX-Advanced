# RF power calibration foundation

The analyzer's digital reference is normalized complex sample magnitude 1 = 0 dBFS, not a known RF input power. The offline `owrx.power_calibration.PowerCalibration` fits measured (dBFS, dBm) pairs for a particular source, profile, frequency, sample rate and documented fixed gain state. It rejects out-of-range measurements, mismatched configurations and excessive residuals. The uncertainty combines reference standard uncertainty and fitted residual RMS; this is not a complete traceable uncertainty budget.

Use a known signal generator, fixed gain (disable AGC), and at least three measured levels spanning 10 dB or more. Include cable/attenuator losses in the reference power at the receiver input. Avoid overload and noise-limited points. A calibration key identifies the exact configuration; do not apply it to different frequencies or DSP paths without separate verification.

The offline contract and tests do not establish any real RSP1 calibration. Live analyzer values remain dBFS and dBFS/Hz until measured device calibration and identity binding are available.

## SDRplay automatic compensation path

SDRuno R1.13 manual section 7 confirms automatic power/S-meter calibration. SDRplay API v3.07 provides calibrated gain values and nominal RF reduction tables. SoapySDRPlay3 RFGR is an index, not dB; IFGR is reduction in dB. For original RSP1 only, runtime status now includes nominal gain reduction using section 5 of the API manual. This is a relative diagnostic, not absolute power. The gain-transfer helper requires a separately established full-scale reference and actual sample-aligned gain; positive external gain is subtracted. Cached control-plane gain cannot be used for live AGC normalization. No invented full-scale constant or new hardware requirement is imposed on normal RX. A future driver adapter must expose sample-aligned calibrated gain and documented full-scale reference, then validate against SDRuno or a reference source. RSP1A has different tables and is not treated as RSP1.

References: https://www.sdrplay.com/docs/SDRplay_API_Specification_v3.07.pdf ; https://www.f1nqp.fr/fichier/SDRplay_SDRuno_User_Manual.pdf ; https://github.com/pothosware/SoapySDRPlay3/issues/96

### Driver calibrated gain readback

The optional SoapySDRPlay3 `get-current-gain` branch (50cdb150a5ff6df1eb8749b75f7f12f6fc05f42e) exposes SDRplay `gainVals.curr` as the read-only named gain `CURRENT`. The private connector reads it without querying a writable gain range. Browser status displays the API value when available; otherwise the original RSP1 nominal reduction is shown. This is control-plane telemetry, not sample-aligned calibration. The system driver is not replaced and the absolute full-scale RF reference remains unverified.

## Optional vendor-reference path (no active calibration)

`OWRX_RF_REFERENCE_FILE` may point to a station-admin supplied JSON list, each record matching original RSP1, source_id, profile_id, sample_rate, frequency_min_hz/frequency_max_hz. Supply full_scale_reference_dbm, reference_gain_db, uncertainty_db, provenance, normalization=`connector_cf32_complex_magnitude`, and optional external_gain_db. The reference must cover the entire actual RF input/sample normalization path. The adapter reads CURRENT fresh, accepts manual gain only, tracks configuration epoch, and stops on changes. The raw IQ analyzer adds explicitly labelled conditional dBm/dBm-Hz estimates; dBFS remains unchanged. Digital clipping invalidates the estimate for the rest of that observation. No reference is bundled; neither the original RSP1 datasheet nor SDRuno manual establishes the missing numeric reference. This is not factory-calibrated live AGC measurement and no extrapolation from RSP1A is used.

## SDRplay family automatic reference selection

General Settings → SDRplay RF power reference accepts a server-local JSON path (legacy OWRX_RF_REFERENCE_FILE remains a fallback). Supported identities: RSP1, RSP1A, RSP1B, RSP2, RSP2pro, RSPduo, RSPdx, RSPdx-R2. Soapy reports RSP2pro as RSP2; use the actual driver key plus unique source/profile for that unit. Each reference requires the existing power/gain/provenance fields plus `frontend: {antenna, channel, bandwidth_hz, settings}` exactly matching connector readback (including IF/HDR/notches where exposed). The reference must cover the entire sampled RF span and fixed gain; ambiguous matches, unknown hardware, missing CURRENT, hardware AGC or missing frontend metadata produce ordinary relative displays. Older RSP1-only reference records must be extended with frontend metadata for automatic use. No factory constants are invented; no reference file is bundled. The normalized IQ measurement readout automatically switches to estimated dBm/dBm/Hz when valid and otherwise displays its original dBFS/dBFS/Hz, including clipping. The legacy waterfall/S-meter remain unchanged. No active user calibration is performed. This is family-wide reference integration, not evidence of factory-calibrated absolute accuracy on each model.

For a stock driver without CURRENT, a trusted record may instead supply `fixed_gain_state: {"RFGR":3,"IFGR":40}` and the full-scale input power specifically for that state. The actual readback must match both values, with AGC disabled and all other reference criteria unchanged. No extrapolation is performed. This alternative does not require an active calibration signal or a modified driver, but still requires a trusted supplied reference. If both direct and gain-transfer records overlap the capture, selection remains ambiguous and falls back to relative units.


## P0–P1 vendor reference evidence plan

The official [Hardware API](https://sdrplay.com/hardware-api/) supports RSP1 through RSPdx-R2, but its gain output is not an absolute full-scale power contract. SDRuno supports calibrated power and its [release notes, v1.33](https://device.report/m/8bbc77e5059b104c65bffe6b7e2f78ac6d17e77cff8795cdf4c1ec395ff212d5.pdf#page=6) define CAT SM2 as a 0.1 dB power reading (SM00668; means -66.8 dBm). No public evidence establishes the required ADC-equivalent full-scale constant. Do not set it to 0 dBm or use ADC bit depth. The independent [rsp-recorder](https://github.com/fventuri/rsp-recorder) WAV writer uses the SDRuno-compatible auxi field unused4 for initial gain in milli-dB; dbOffset is an opaque compatibility value. Whether SDRuno playback actually applies the metadata is a testable hypothesis, not established.

P0: use a reproducible synthetic IQ stimulus without an RF generator or a hardware connection. On Windows with SDRuno 1.33 or newer:

1. Run `python ci/station-acceptance/sdruno_reference_probe.py generate vendor-probe --center 7100000`. It produces nine WAVs, with a 1 kHz offset tone, three amplitudes and three gain metadata values. Full default matrix adds 145 and 435 MHz.
2. Open each WAV in SDRuno, set the VFO A to the WAV center, use RMS power, AM bandwidth wide enough to pass the 1 kHz tone, zero external gain/offset, no notch/NR, and play the file. Keep the same mode/filter for all cases. Connect SDRuno CAT to one end of a virtual serial pair and the acquisition script to the other; install pyserial if needed.
3. During playback run e.g. `python ci/station-acceptance/sdruno_reference_probe.py collect vendor-probe f7100000-g20-p40 --port COM12 --baud 9600`. The program checks the VFO before/after reading, records raw CAT SM2 replies and fixture hashes. Repeat all nine cases (restart playback as needed). A longer fixture duration may be specified at generation time.
4. Run `python ci/station-acceptance/sdruno_reference_probe.py evaluate vendor-probe`. It checks amplitude and gain differences, stable readings, and residuals of the hypothesized P_dBm = P_dBFS + C - G law. The results are evidence of SDRuno playback behavior only; even a pass does not automatically authorize any live hardware reference. A fail (e.g. gain metadata ignored) rules out that transfer route. Correlate real API gain values and connector normalization with a same-receiver SDRuno measurement before promoting a reference.

P1: the [SDRconnect API 1.0.3](https://www.sdrplay.com/docs/SDRconnect_WebSocket_API.pdf) documents signal_power as Double (dB), not explicitly dBm, and its [device support page](https://sdrplay.com/sdrconnect/) excludes original RSP1. The read-only `sdrconnect_reference_probe.py` acquires center, VFO, rate, bandwidth, antenna, gain state, overload, running status and power/SNR through get_property only; it checks primary/secondary correlation and unchanged before/after state. Run with Python websockets installed against an already running SDRconnect WebSocket service: `python ci/station-acceptance/sdrconnect_reference_probe.py ws://127.0.0.1:5454`. No tuning or device-start operations are issued. It is not a second hardware owner or a production absolute calibration source. An asynchronously polled scalar cannot calibrate wideband samples or AGC transitions. Sample-associated gain telemetry remains dependent on an actual driver callback/stream contract and independently verified normalization.

Neither tool creates a trusted RF reference JSON; synthetic values and unverified vendor dB cannot change the receiver display. Existing runtime fallback and all accepted receiver features are unchanged.


## Public-source audit: factory absolute reference (2026-12-16)

No end-user measurement or manual calibration is assumed by this workstream. Existing CAT and WebSocket probes remain developer research tools, not a condition imposed on a station administrator. P0 is **open**; do not describe the existing reference selector as factory auto-calibration.

| Evidence | Establishes | Does not establish |
| --- | --- | --- |
| [Official Hardware API 3.15](https://sdrplay.com/hardware-api/) | Native API supports all eight RSP model identities and supplies IQ samples. | A public conversion from raw IQ mean-square to antenna-input mW. |
| [SoapySDRPlay3 gain discussion](https://github.com/pothosware/SoapySDRPlay3/issues/96) and [vendor technical response reproduced in dumphfdl discussion](https://github.com/szpajder/dumphfdl/discussions/25) | The vendor API has frequency-dependent calibrated gain values; RFGR is a state index and IF AGC uses an ADC-relative RMS target. | An absolute reference at zero gain or permission to equate AGC target with RF input power. |
| [Stock SoapySDRPlay3 Settings.cpp](https://github.com/pothosware/SoapySDRPlay3/blob/f8cbb81a5215e16da2334bd5215f8d95d50675f1/Settings.cpp) and [Streaming.cpp](https://github.com/pothosware/SoapySDRPlay3/blob/f8cbb81a5215e16da2334bd5215f8d95d50675f1/Streaming.cpp) | Stock named gains are IFGR and RFGR; CF32 uses xi/32768 and xq/32768 (native CS16 format advertises 32767). Gain change flags exist; the stock event handler does not expose calibrated gain values to the sample consumer. | A power-calibrated sample stream, or a reliable mapping between a control-plane read and buffered IQ blocks. |
| [SDRuno SDK controller](https://github.com/SDRplay/plugins/blob/b23a00b993289c08a536e3e4095301fc819fe6ec/include/iunoplugincontroller.h) and [stream observer](https://github.com/SDRplay/plugins/blob/b23a00b993289c08a536e3e4095301fc819fe6ec/include/iunostreamobserver.h) | Official plugin interface provides GetPower, GetSNR, receiver configuration getters and complex stream observation. | That GetPower is synchronized with a particular raw ADC block, or that the observed plugin stream uses the same normalization as Soapy CF32. It is a host interface requiring SDRuno, not a Linux hardware API. |
| [Radio JOVE RSP1A evaluation, Flagg 2021](https://radiojove.net/SUG/Pubs/Evaluating%20the%20Accuracy%20of%20the%20Power%20Display%20in%20%20SDRUno%20and%20the%20RSP1A%2C%20Flagg%20%282021%29.pdf) | Independent evaluation of antenna-input power readings from an actual RSP1A with SDRuno. | A raw-IQ reference constant or a transferable calibration for the original RSP1. |
| [Reeve, Cohoe VLF initial observations, p. 7](https://reeve.com/Documents/Articles%20Papers/Reeve_CohoeVLFInitial.pdf#page=7) | An approximately 10 dB difference observed between two SDRuno display readings in a particular RSP2Pro setup. | A universal +10 dBm ADC reference: the comparison is not a raw sample measurement, and the two displayed quantities can have different bandwidth and scale conventions. |
| [KA9Q native SDRplay driver](https://github.com/ka9q/ka9q-radio/blob/main/src/sdrplay.c) | Another native-API implementation explicitly leaves absolute input levels uncalibrated (rf_level_cal = NAN). | An independently validated numerical substitute for the missing reference. |

The missing contract is a vendor-defined equivalent input power for mean(I^2+Q^2)=1 at a known gain, or an equivalent calibrated conversion for each supported model and relevant RF path. Given the observations P_dBFS and G_dB alone, the absolute intercept C in P_dBm = P_dBFS + C - G cannot be inferred: changing C changes every reported RF level by the same amount without changing either observation. ADC resolution, maximum safe input power and AGC target do not remove this ambiguity. Nor does a calibrated S-meter accuracy report without corresponding raw IQ and gain metadata. A reference also needs an explicit gain sign/convention, frequency/antenna/IF path applicability and uncertainty.

P1 remains open: native SDRplay GainChange events provide calibrated currGain and the stream callback provides firstSampleNum and grChanged. Correlating an event with the actual first affected sample requires a documented ordering contract, handling reset/overflow, and transporting the per-block metadata through the connector. Stock SoapySDRPlay3 does not deliver that metadata to OpenWebRX readStream consumers. A periodically polled CURRENT value cannot be used to normalize a mixed-gain FFT. See [SDRuno release notes](https://www.sdrplay.com/docs/SDRplay_SDRuno_Release_Notes.pdf) for the vendor's own IQ-packet gain alignment improvement.

SDRuno SDK access does not solve exclusive ownership of the live receiver by a separate Linux driver. SDRuno is end-of-life ([official download page](https://sdrplay.com/sdruno/)); SDRconnect is a separate receiver host and excludes the original RSP1. Do not install a second hardware owner, label vendor-reported dB as dBm without a unit contract, or substitute a guessed constant to make the acceptance item green. The currently tested production fallback remains unchanged.

A reproducible vendor-published conversion formula/table, or an independently acquired matched reference dataset that contains actual RF input dBm, raw IQ normalization, calibrated gain and configuration, can unblock P0 without end-user calibration. This audit does not establish such a dataset. No live hardware measurement was performed in this audit; SDK header inspection is not a vendor runtime test.

## Sample-aligned gain compensation foundation (P1)

The [SDRplay Automatic Gain Control Reference Note, R2v0.0 (2014)](https://expydoc.com/doc/4741235/automatic-gain-control--agc--reference-note), section "Handling USB Latency for gain changes", describes the legacy API's grChanged flag as locating a gain update within a USB packet; subsequent packets may be measured with the new gain. It does not identify an exact sample inside the transition packet or define ordering between the v3 GainChange event and stream callback. The v3 driver adapter therefore must not infer sample alignment from event arrival or a CURRENT poll. Discard the transition packet and any uncertain settling interval; invalidate association on reset, lost samples, overload, tuner/path changes or ambiguous events. Extend firstSampleNum across wrap only within an uninterrupted epoch.

The reference analyzer now has an explicit GainSpan contract and SpectrumEstimator.estimate_gain_corrected. Given actual gain G_i for each settled span, it applies x_i * 10^((G_ref - G_i)/20) before the window/FFT, returning tone power and PSD at the common reference gain. Gain spans must cover the frame without gaps/overlaps; the producer must assert that gain, settling and overload status are known. ADC clipping invalidates the corrected frame. A separate full-scale RF reference at G_ref is needed to convert the result to mW or dBm. Do not relabel these results as calibrated RF power. Gain-dependent noise figure, phase/frequency-response changes and analog compression are not corrected by a scalar.

The integration tests exercise a known tone across multiple gain changes with four FFT windows, noise PSD and gain-reference transfer, plus gaps/overlaps, invalid gains, clipping and unsettled intervals. This is the numerical P1 foundation only: no production connector currently emits validated GainSpan metadata, and ordinary RX/FFT/AGC are unchanged.

Additional P0 lead: [Steve Andrew's RSP Spectrum Analyser](https://www.spectrumanalyser.co.uk/) supports the RSP family and displays RF power, but the public documentation located in this audit does not expose a transferable raw-IQ full-scale calibration constant. The 2014 AGC note explains known gain reductions and ADC-relative control rather than an absolute RF reference. Neither establishes an original RSP1 factory reference; P0 remains open.


## Multi-vendor hardware measurement (Airspy phase 1)

Airspy R2/Mini and HF+/Discovery already use separate stock Soapy drivers. The
private connector now exposes driver identity, serial (where provided), and
Airspy biastee/bitpack readback; both Airspy sources use the existing private
connector when installed and otherwise retain the standard connector.
Readback is diagnostic control state, not sample-associated calibrated gain.
The Airspy adapter uses the same observation configuration epoch and IQ
analyzer as SDRplay. No additional receiver owner is started.

* [SoapyAirspy Settings.cpp](https://github.com/pothosware/SoapyAirspy/blob/master/Settings.cpp):
  LNA/MIX/VGA are 0..15 stage indices; the getters return cached settings.
  AGC controls LNA and mixer. Hardware key does not identify R2 versus Mini.
* [SoapyAirspyHF Settings.cpp](https://github.com/pothosware/SoapyAirspyHF/blob/master/Settings.cpp):
  LNA and RF controls use nominal 6 dB steps and cached state.
* [libairspyhf API](https://github.com/airspy/airspyhf/blob/master/libairspyhf/src/airspyhf.h):
  the preamp's nominal +6 dB is compensated digitally. The
  [sample conversion](https://github.com/airspy/airspyhf/blob/master/libairspyhf/src/airspyhf.c)
  additionally applies sample-rate-dependent filter gain compensation.
* [Discovery official description](https://airspy.com/airspy-hf-discovery/):
  internal digital IF AGC remains active with analog AGC disabled. Stock Soapy
  cannot report its sample-associated state or effective compression.
* [KA9Q Airspy](https://github.com/ka9q/ka9q-radio/blob/main/src/airspy.c) and
  [AirspyHF](https://github.com/ka9q/ka9q-radio/blob/main/src/airspyhf.c)
  explicitly leave RF level calibration unset. Do not import an offset from these drivers.

P0: Airspy R2/Mini may select an independently trusted exact-state reference
from General Settings / Airspy R2/Mini reference file (or
OWRX_AIRSPY_RF_REFERENCE_FILE). No reference is bundled. Require an explicitly
configured serial matching driver readback, source/profile, driver=airspy,
hardware="Airspy R2" or "Airspy Mini" (model asserted by the reference provider),
sample rate, complete sampled frequency coverage, frontend antenna/channel/
bandwidth/settings, exact fixed_gain_state with LNA/MIX/VGA indices, normalization
connector_cf32_complex_magnitude, full_scale_reference_dbm, uncertainty_db and
provenance. AGC must be off for this particular estimate, not for receiving.
Cached driver state is not an RF measurement, and the reference provider must
validate the complete path and linear region. Do not infer the model from the
sample rate or transfer the offset between different serials. HF+ and
Discovery currently retain dBFS, including with a disabled analog AGC; future
support requires a validated reference and internal digital gain/linearity
contract. All existing ordinary reception continues unchanged.

P1: slice_gain_spans intersects exact gain intervals with FFT frame boundaries;
it preserves transition status and rejects gaps/overlap. It is shared by future
SDRplay and Airspy native adapters. It must be called with spans from one
uninterrupted stream epoch; a host-clock poll is not a substitute. No live
sample-aligned metadata transport is implemented yet.

Tests use synthetic reference records only; no physical Airspy calibration or
hardware verification is claimed. The stock driver RF gain values must not be
summed and treated as actual dB. Existing SDRplay reference configuration and
behavior are unchanged.


## P1 observation data plane and RF-domain VBW

GainSpan now lives in a standard-library-only metadata module, independently
of NumPy. MeasuredIQBlock transports raw CF32 bytes, a capture-relative sample
start, a hardware epoch and either exact spans or no reliable metadata. The
observation producer preserves these spans across its queue and exact capture
limit; an epoch change or sample discontinuity ends that capture rather than
silently splice samples. Normal byte-only adapters remain unchanged. WebSocket
sample consumers receive optional gain_metadata events ahead of the existing
OWS1 frame. Raw IQ is never gain-normalized in place.

A native adapter may supply an explicitly validated sample_aligned_gain_reference
with reference_gain_db, offset_db (RF input dBm for common-gain unit complex
magnitude, including applicable external gain), uncertainty_db and provenance.
The analyzer uses sample-aligned compensation before FFT, independent RF-domain
linear-power VBW, corrected peak frequency, absolute PSD bins and integrated
channel power. Missing or unsettled gain clears only the RF average and falls
back to raw dBFS; the next reliable frame may recover. The UI uses corrected
bins and peak frequency only when absolute estimates are valid. The fixed
reference path is retained. No new vendor constant is introduced.

This is a tested-by-CI synthetic adapter contract, not an assertion that the
stock native connector already emits these blocks. SDRplay API 3.07 and the
official example expose firstSampleNum, grChanged and currGain separately,
without an explicit sample-level ordering guarantee. Airspy stock Soapy
readback is cached; HF+ internal digital IF gain is not exposed. A native
producer must establish actual sample association and validity before enabling
this contract. P0 absolute reference evidence is still missing for the
supported hardware families. Server and browser recordings preserve raw IQ. See the observation API
for the optional SigMF reference and gain interval extension; its presence
does not establish factory calibration.


## P0 further public measurement evidence and frequency response

[Airspy R2, measured (October 2026)](https://github.com/musithang/sdrtop/blob/main/user_docs/airspy-r2-measured.md)
reports relative stage changes on one R2, with an LNA table valid only in
88–170 MHz and analog IF compression preceding ADC saturation. It explicitly
does not measure absolute levels, Mini, or other firmware. No measured gain
table or fixed overload threshold from this individual radio is enabled
by default. ADC clipping alone is not proof of an analog linear regime.

[Uppsala University thesis UPTEC F 18035, section 6.1](https://www.diva-portal.org/smash/get/diva2%3A1229027/FULLTEXT01.pdf)
reports signal-generator-based Airspy R2 calibration and frequency-dependent
correction models over 30–300 MHz for its specific DSP measurement path.
The available text does not establish a transferable normalized-IQ
full-scale reference for our supported devices. No thesis coefficients are
bundled. Original PDF page-image verification was unavailable.

The optional trusted reference record now supports frequency_correction_db:
an ordered array of [RF frequency Hz, correction dB] knots. A reference
provider must establish the base offset and the validity of linear
interpolation throughout each segment (including filter changes). The whole
sampled RF span must be covered. Both SDRplay and Airspy R2/Mini selectors
carry the optional correction to the normalized analyzer; the latter
applies power factors to tone and PSD bins before peak selection and
channel integration. A common scalar is not used for the whole channel
when a frequency response is supplied. Synthetic two-tone tests verify
absolute peak frequency and integrated channel power. No guessed response
or absolute reference is used for receivers without verified data.


### Live Airspy hardware control

The receiver advertises the source gain family and uses driver readback to render
Airspy-specific named gain controls. The user may apply the complete manual
state (R2/Mini LNA/MIX/VGA indices; HF+ LNA/RF nominal dB) or switch to AGC when
the driver exposes adjustable stages. Commands reuse the existing authorized
sethardwaregain path and private connector's MultiGainSpec. Device ranges and
steps are validated, and the runtime property layer is updated only after a
successful control socket send. A successful send is not a hardware ACK; the
readback display explicitly labels cached values. HF+ internal digital AGC is
not observable through stock Soapy. Fixed-reference captures invalidate their
reference epoch on changes. No new factory reference or sample-aligned hardware
producer is claimed. The main S-meter retains its existing relative scale.
