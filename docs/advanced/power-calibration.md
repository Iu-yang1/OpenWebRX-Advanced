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
