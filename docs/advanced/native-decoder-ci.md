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
