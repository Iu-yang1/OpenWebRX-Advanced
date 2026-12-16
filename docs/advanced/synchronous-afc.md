# Enhanced synchronous detection / AFC

PL-330 manual (Synchronous Detection) and SDRuno SAM describe selectable USB/LSB for AM broadcasts. This implementation is independent; proprietary PLL internals are not documented. AM and SAM use optional carrier reconstruction, coherent projection, and DSB/USB/LSB selection. Carrier estimation occurs before sideband projection. The signed complex FIR is a windowed Hilbert half-band projection with 64-sample delay; fallback envelope and crossfade weight have the same delay. In a carrier fade, the fallback envelope contains both sidebands. Disabled AM remains native envelope; disabled SAM remains native AFC. Old two-field sam_tracking configurations default to both. Existing normal USB/LSB demodulation is not treated as a full-carrier AM signal.

References:
- https://device.report/m/8d4b7624ce65b74f25db9ef3e576810455045835bd233367edca8bf1dab9d564
- https://www.manualslib.com/manual/1244358/Sdrplay-Sdruno.html?page=18
- https://github.com/Iu-yang1/SkyRoof-Plus/blob/master/docs/architecture/rx-afc-v4.zh-CN.md
