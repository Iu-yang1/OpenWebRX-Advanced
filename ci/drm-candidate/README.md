# Rafael Dream DRM candidate

The core is pinned to [rafael2k/dream 6a1380ac94eaae68fbb40db5e3c2d8f8eca116a6](https://github.com/rafael2k/dream/commit/6a1380ac94eaae68fbb40db5e3c2d8f8eca116a6), and the OpenWebRX status adapter to [wwek/dream fddf0cc69d0085d864d35e43e761de76104cfb17](https://github.com/wwek/dream/commit/fddf0cc69d0085d864d35e43e761de76104cfb17). This is a separate candidate lane: no replacement of the Test5 package, sources.json, current station or master.

## Scope
- Use Rafael's native console stdio (48 kHz interleaved int16 IQ input and stereo PCM output) and FileTyper path; do not overlay older receiver, MSC, SDC, reverb, or PulseAudio files.
- Port the wwek status JSON/Unix stream socket to the receiver loop, keeping the existing JSON format and media extraction. Poll synchronously to avoid concurrent access to receiver state; disconnect incomplete writes instead of delivering corrupted JSON.
- Preserve the verified FDK output-buffer capacity fix only. Use Rafael's vendored FDK implementation and upstream CRC stripping, concealment, rate logic, and xHE-AAC tests. Further changes must be based on candidate evidence.
- Run upstream native xHE-AAC tests without skips, anonymous IQ pipe test and actual FMGold xHE-AAC capture replay. Require xHE service metadata and at least five seconds with PCM RMS >=100 (not merely nonzero samples).
- Build with vendored FDK locally. Its upstream fdk-aac.pri explicitly warns about GPL binary redistribution compatibility. CI publishes patch and logs, not a linked binary or recorded broadcast. Station source build is separate and must pass the same tests before activation. No public binary release until license review.

## Reproduction
Run in an Ubuntu 26.04 amd64 build environment with the dependencies from .github/workflows/drm-rafael-candidate.yml:
```sh
python3 ci/drm-candidate/build.py candidate-work --jobs 2
python3 ci/drm-candidate/acceptance.py candidate-work/build/dream /path/to/FMGold_xHE_ModeB_9khz.flac candidate-report
```
The fixture is from https://sourceforge.net/projects/drm/files/samples/DRM%20sample%20recordings/ . Record the SHA256; the file is not copied into this repository. The candidate is not selected automatically; retain the working Dream wrapper and package until acceptance. Live CNR-1 and all metadata/data services still need station acceptance. If any candidate check fails the existing decoder remains unchanged.

## Local activation (explicit)

Re-run current acceptance.py to record the binary hash, then use `python3 ci/drm-candidate/activate.py verify candidate-work candidate-report`. With root privileges, `python3 ci/drm-candidate/activate.py activate candidate-work candidate-report` installs the exact verified binary under a hash-specific directory, writes only 91-drm-rafael.conf and restarts OpenWebRX. `python3 ci/drm-candidate/activate.py rollback` restores that override. Existing 90-drm-full-fdk.conf, distro packages, existing manually installed candidate and user settings remain untouched. The activation command does not prove live reception; real DRM playback is still an explicit station test. Existing installations that already work need not be reactivated.
