# Absolute RF power calibration — retired

Operator scope decision, 2026-12-16: remove the experimental cross-device RF
absolute power module from the current release. The original OpenWebRX
S-meter and waterfall scale remain unchanged. The independent IQ/IF analyzer
reports normalized complex-sample dBFS and dBFS/Hz, not antenna-port power.

The previous vendor-reference JSON loaders, calibration model, sample-aligned
gain compensation, probes and custom RF SigMF extensions are removed from
production and tests. Existing external files and recordings are not modified.
Old settings and reference environment variables no longer affect measurement.
Historical research remains accessible in Git history.

SDRplay RFGR/IFGR and Airspy named gain/AGC controls, driver-reported current
gain, and nominal RSP1 gain reduction remain supported independently of power
calibration. A reported gain index or nominal reduction is not RF input power.
See the revised roadmap and hardware acceptance ledger for release scope.
