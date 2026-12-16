# Enhanced synchronous detection / AFC

PL-330 manual (Synchronous Detection) and SDRuno SAM describe selectable USB/LSB for AM broadcasts. This implementation is independent; proprietary PLL internals are not documented. AM and SAM use optional carrier reconstruction, coherent projection, and DSB/USB/LSB selection. Carrier estimation occurs before sideband projection. The signed complex FIR is a windowed Hilbert half-band projection with 64-sample delay; fallback envelope and crossfade weight have the same delay. In a carrier fade, the fallback envelope contains both sidebands. Disabled AM remains native envelope; disabled SAM remains native AFC. Old two-field sam_tracking configurations default to both. Existing normal USB/LSB demodulation is not treated as a full-carrier AM signal.

References:
- https://device.report/m/8d4b7624ce65b74f25db9ef3e576810455045835bd233367edca8bf1dab9d564
- https://www.manualslib.com/manual/1244358/Sdrplay-Sdruno.html?page=18
- https://github.com/Iu-yang1/SkyRoof-Plus/blob/master/docs/architecture/rx-afc-v4.zh-CN.md

## Per-client AFC

Optional, default off. The selector applies a phase-continuous NCO after decimation and before channel filtering, not a shared hardware retune. AM/SAM use dominant carrier estimation; CW uses the selected passband midpoint; FM uses channel-restricted discriminator DC checked against spectral centroid; USB/LSB support an explicitly known pilot pitch only. Secondary digital modes bypass AFC and enhanced SYNC to keep their input contract. Frequency/rate/passband changes reset tracking. The current implementation has single-target confirmation and hold, not the complete SkyRoof multi-target Kalman/relative speech tracker. Ordinary suppressed-carrier SSB has no unique absolute CFO. Local and independent AF capture use the same control settings; raw IQ/IF observations remain unchanged. The NCO cannot recover energy already removed by RF/decimation filtering. FM speech bias, neighbor capture, weak-signal performance and real speech corpus require additional validation.

References for selectable sidebands: [KiwiSDR CHANGE_LOG](https://github.com/jks-prv/KiwiSDR/blob/master/CHANGE_LOG), [QEX, Synchronous Detection of AM Signals](https://www.arrl.org/files/file/Technology/tis/info/pdf/9209qex009.pdf). CI exercises both signed sidebands, sample-block continuity, AFC polarity, known-pilot mode, FM discriminator bias on a deterministic modulation fixture, noise, and selector insertion/reset/bypass.
