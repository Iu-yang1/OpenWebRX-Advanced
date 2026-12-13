# Native decoder CI — Resolute / amd64

Target: Ubuntu 26.04, system Python 3.14, CSDR/PyCSDR 0.18.45. The original
`buildall.sh` remains available for upstream-style local builds. This pipeline
uses a disposable container and pinned source commits, not cross-distribution
binary packages. The CSDR and PyCSDR builds are exact-version ABI fixtures for
DAB, DigiHAM and skimmer and are not included in the decoder artifacts.

## Groups

- dream: headless Dream with system FDK-AAC, status socket and IQ/PCM CLI checks.
- dab: native CSDR-ETI and Python bindings, actual ETI decoder construction, Dablin.
- voice: CodecServer, DigiHAM, PyDigiHAM; AMBE availability requires a separate
  working codec provider, not implied by compiling the libraries.
- skimmer, hd-radio, aviation, uat, data and rds: pinned upstream package recipes.
- system: records distro package availability, not a claim of source build.
- pending/external: explicit inventory entries for remaining features, including
  MSK144, M17, APRS symbols, SatDump, LoRa and Whisper. No false success status.

The registry test compares all optional feature IDs with the actual
FeatureDetector dictionary. Each group builds independently, installs into its
own CI container, performs smoke checks, and publishes binaries, patched source
archives, checksums and provenance. No station upgrades or release publication
are automatic. A passing import or CLI smoke test is not RF decoding evidence.
Before installing a group on the station, use apt simulation with explicit
package filenames, verify SHA256SUMS and ensure no core library downgrade.

Use the Native decoder packages workflow. Artifacts from failed groups are not
published as installable bundles. Install only needed groups, not every package.

## Resolute compatibility fixes

Run 49072167679: DumpVDL2 and DumpHFDL need explicit libglib2.0-dev build dependencies. Dump978 requires a Boost.Asio 1.90 API port (io_context, executor strands, resolver results, timer and post APIs). The original source commits remain pinned; changed packages use +advanced.resolute2. The UAT smoke test exercises the executable help and stdin EOF path.

Run 49072692122: aviation passed. Dump978 reached Stratux serial compilation but the prepended Asio header initialized glibc feature macros before the source's definitions. Preserve the first include location and header guards, use guarded _DEFAULT_SOURCE, and remove obsolete _BSD_SOURCE. Keep -Werror and hardware flow control. Dump978 rebuild version: +advanced.resolute3.

## Test5 station bundle

All optional features are tracked; the matrix includes APRS assets, ADS-B, M17, MSK144, RADE, sonde and LoRa additions. System decoder DEBs are fetched from Resolute, and the main application is built in the same workflow. The station bundle rejects absent, duplicate or corrupt packages and carries its coverage manifest. TetraRX's compatible source and redistribution are not yet verified; AMBE requires a working provider and Whisper requires a configured external service. Do not describe the candidate as full coverage. Native smoke checks use real pipes and do not claim successful RF decoding. The station installer uses an ephemeral indexed APT repository and never passes local DEB filenames to apt. It falls back to dpkg unpack plus APT dependency repair for parser/cache failure, preserves configuration, verifies all installed packages and runs FeatureDetector as the service identity. Ordinary OS dependencies can be fetched from configured repositories; this is an upgrade of an existing CSDR 0.18.45 station, not an offline or clean-system installer.

## Complete decoder package inventory (Test5 follow-up)

TetraRX is available from the official OpenWebRX+ Noble package repository: the original 1.0.20260612 amd64 DEB is pinned by repository commit and SHA256. Its only declared dependency is libc6 >= 2.34. It is not a native source rebuild: verify install, ldd and the actual IQ/PCM/FIFO streaming command in Resolute before inclusion. Review matching source and redistribution terms before a public release. Voice builds pinned mbelib-neo v2 and its CodecServer software adapter, with corresponding source archives, and queries AMBE availability on a temporary CodecServer socket. Software codec patent/licensing review remains a release consideration. The installer adds the softmbe device only if absent, preserves existing settings and restarts CodecServer. The first ADS-B CI failure revealed an unterminated spinner initializer under modern GCC; expand the buffer by one, keep modulo-4 and -Werror. The LoRaRX stream test exposed a missing -j option despite the existing JSON file/pipe implementation; restore the argument parser branch. The mbelib-neo Debian packaging is adapted from 0xAF/openwebrxplus-docker-builder commit 00bed9d7efafd0077a2c12688967aa9b7bb00020.

### Test5 follow-up: run 49080595602

The voice group built and installed every package but failed the real AMBE query on a non-default Unix socket. The pinned DigiHAM implementation ignored its path argument. Honor the configured path, reject paths that cannot fit in sockaddr_un, close failed connection descriptors and keep TCP service string storage alive. Keep the existing real CodecServer protocol smoke test. Dump1090 hit GCC's calloc-transposed-args diagnostic in net_io.c; correct argument order while retaining -Werror. Both adaptations are covered by source-patch tests and must pass the native build matrix before bundle assembly.

### Test5 follow-up: run 49081582481

18 of 19 decoder groups passed, including the corrected voice group and its actual AMBE socket check. Dump1090 subsequently hit the GCC unterminated-string-initialization diagnostic in ais_charset.c. Extend both the definition and header declaration to 65 bytes; preserve all 64 six-bit lookup values. A review of later source files found a second transposed calloc in adaptive.c, corrected without changing allocation size. Keep strict warnings enabled and exercise all four source adaptations in the registry tests. The Dump1090 package revision is now advanced.resolute4.

### Test5 installer preflight correction

The pinned CSDR and PyCSDR Debian source changelogs report 0.18.45, but CMakeLists.txt and setup.py still embed 0.18.2. Compare the installed libcsdr0 and python3-csdr package releases (allowing Debian revision suffixes) and import the runtime binding. Print internal version strings for diagnostics instead of asserting equality to the package release. Execute this same preflight against actual core fixtures in the native CI, in addition to regression tests for stale embedded versions and incorrect package metadata. Existing Test5 decoder binaries are unaffected.

### Test5 DRM PCM follow-up (Dream resolute3)

Station logs confirm full FDK-AAC 2.0.3 eliminates the repeatable SIGSEGV from Ubuntu fdk-aac-free and opens CNR-1 xHE-AAC/USAC/SBR. It still reports output buffer too small. Pass the actual allocated PCM capacity (8 × 4096 INT_PCM samples) to FDK before consulting StreamInfo. Derive sample dimensions and sample rate from successful decoded frames, and reconfigure the audio resampler on rate transitions. Fix FDK library-info capacity and failed configuration handling. A C++ mock exercises zero pre-decode dimensions, 4096-sample USAC stereo, dynamic mono/rate changes, AAC CRC prefix and failure. The pinned upstream fio_ RSCI recording actually decodes AAC+SBR despite the filename; use it as a real legacy AAC regression with isolated complete FDK 2.0.3 and require nonzero PCM. This does not claim true xHE-AAC RF acceptance. The Dream DEB does not redistribute the complete FDK library; retain the station's tested private FDK wrapper for this hotfix. Final full-FDK runtime packaging/license review and live xHE-AAC acceptance remain open.

### Dream resolute4: xHE-AAC framing recovery

Station resolute3 opens real CNR-1 USAC and decodes 32 kHz mono, 2048 samples per frame; intermittent FDK 0x4002 and payload underruns remain. ETSI ES 201 980 §5.3.1: validate directory count and boundaries before mutating the carry buffer; recover a damaged header from the repeated directory count; preserve delayed 0xFFE/0xFFF borders, discard the incomplete tune-in AU, and reset contaminated carries on invalid framing. Check AU CRC16 independently while retaining CRC bytes for FDK TT_DRM. Test production parser with synthetic cross-frame vectors, damaged header/directory, delayed starts, zero borders, and recovery. The tests do not prove that all station parse errors are framing defects; RF CRC failures and codec errors remain separately observable. Continue existing full-FDK private runtime and legacy AAC RSCI regression.

### Dream resolute5: PCM stage localization

Station resolute3 reports real decoded USAC parameters (32000 Hz mono, 2048 samples) but no audible output. Add opt-in `OWRX_DRM_PCM_TRACE=1` per-superframe good/bad AU counts and RMS/peak/sample counts at decoded PCM, post-resampler, post-reverb and final int16 output. This is instrumentation, not a claim of an audio fix. Add an actual pinned Dream SpeexResampler + libspeexdsp 32→48 kHz test (2048→3072 samples, 1 kHz sine, RMS and frequency tolerance). The old Reverb code has pass-by-value and integer-ramp defects; do not change its output semantics until traces establish the current failure. Real xHE-AAC IQ replay is still needed for full acceptance.
