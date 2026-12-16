# RF power calibration foundation

The analyzer's digital reference is normalized complex sample magnitude 1 = 0 dBFS, not a known RF input power. The offline `owrx.power_calibration.PowerCalibration` fits measured (dBFS, dBm) pairs for a particular source, profile, frequency, sample rate and documented fixed gain state. It rejects out-of-range measurements, mismatched configurations and excessive residuals. The uncertainty combines reference standard uncertainty and fitted residual RMS; this is not a complete traceable uncertainty budget.

Use a known signal generator, fixed gain (disable AGC), and at least three measured levels spanning 10 dB or more. Include cable/attenuator losses in the reference power at the receiver input. Avoid overload and noise-limited points. A calibration key identifies the exact configuration; do not apply it to different frequencies or DSP paths without separate verification.

The offline contract and tests do not establish any real RSP1 calibration. Live analyzer values remain dBFS and dBFS/Hz until measured device calibration and identity binding are available.
