# OpenWebRX-Advanced

Full-local Docker image for Linux amd64. Use a named volume to keep station data across upgrades.

```bash
docker pull ghcr.io/iu-yang1/openwebrx-advanced:2.2.1
docker run -d --name openwebrx --restart unless-stopped --shm-size=256m \
  -p 8073:8073 -v station-data:/var/lib/openwebrx ghcr.io/iu-yang1/openwebrx-advanced:2.2.1
docker exec -it openwebrx openwebrx admin adduser admin
```

[http://localhost:8073/](http://localhost:8073/) · [Docker Compose / USB](docker/advanced/README.md)

**An enhanced, multi-user web SDR receiver for amateur radio, weak-signal listening and radio observation.**

[Releases](https://github.com/Iu-yang1/OpenWebRX-Advanced/releases) · [Actions / builds](https://github.com/Iu-yang1/OpenWebRX-Advanced/actions) · [Issues](https://github.com/Iu-yang1/OpenWebRX-Advanced/issues) · [中文说明](README.zh-CN.md)

OpenWebRX-Advanced is an independent community fork of [OpenWebRX+ (luarvique)](https://github.com/luarvique/openwebrx), building on the original [OpenWebRX](https://github.com/jketterl/openwebrx). It retains the upstream web receiver and plugins, while adding a more complete receiver DSP chain, native decoder integration, and repeatable station-upgrade verification.

## What makes Advanced different?

| Area | Advanced capabilities |
| --- | --- |
| RF / hardware | SDRplay RFGR / IFGR, hardware AGC, driver-reported gain and range readback via an isolated Soapy connector. Actual capabilities depend on the device and driver. |
| Digital IF / IQ | Wideband and channel NB, complex IF notch, IF shift and independent passband edges, DC removal, manual IQ correction and optional statistical IQ estimation. |
| Demodulation | Native AGC bypass and custom attack / release / hang / reference / maximum gain, gain telemetry, optional SAM carrier tracker with envelope fallback. |
| Listening audio | Spectral Wiener-like NR, adaptive NLMS NR/ANF, manual and automatic notches, CW APF, HPF/LPF, three-band EQ, AF leveler and stereo processing. |
| Neural NR | Native RNNoise and DeepFilterNet3 (Rust/Tract, embedded model), adjustable strength and latency-aligned mix; no runtime PyTorch or model download. |
| Web interface | WebGL/worker waterfall paths, responsive scrollable receiver sidebar, one-click collapse, contextual hints, plugin access and DSP diagnostics. |
| Native performance | C++ IQ correction with scalar/AVX2/NEON dispatch; native buffer lifecycle fixes and multi-client resource tests. |
| Decoders & observation | Expanded pinned native package inventory, JS8 decoder integration, CW skimmer, digital voice, broadcast, aviation, data and SatDump weather-satellite reception paths. |

The audio enhancement path is separate from digital decoder input. IF processing acts before demodulation and can affect decoder input; neural speech NR is intended for listening to voice, not CW or digital modulation. New enhancements are optional. Native AGC timing is specified as gain-ramp time constants, and SNR diagnostics are model estimates rather than calibrated RF measurements.

## Docker deployment (release candidate)

The Full Ubuntu 26.04 amd64 container (including local software AMBE and TetraRX) is the main container release target, under acceptance using the exact native station bundle. See [Docker build, USB and deployment instructions](docker/advanced/README.md) for the candidate artifact, persistent station data and hardware/redistribution limits. No public registry tag is claimed before the container CI and release audit pass.

## Installation and upgrade

The integrated station bundle currently targets **Ubuntu 26.04 (Resolute), amd64, system Python 3.14, existing CSDR/PyCSDR 0.18.45-based OpenWebRX station**. It is an upgrade bundle, not an offline or clean-system installer. ARM64 native DSP kernels and neural speech replay are tested separately; this does not imply an ARM64 station DEB bundle.

1. Open [Releases](https://github.com/Iu-yang1/OpenWebRX-Advanced/releases) and follow the exact-version station bundle link in the release notes. GitHub Actions artifacts may require login and have limited retention. The attached application DEB by itself is not the full station upgrade.
2. Take a station backup or VM snapshot. Extract the Actions ZIP and its contained tar.gz into a separate directory.
3. From the extracted bundle directory run:

   ```bash
   sha256sum -c SHA256SUMS
   sudo bash install.sh
   ```

4. Check the installed versions, runtime requirements and running service:

   ```bash
   sudo /usr/bin/python3 verify_station.py manifest.json
   systemctl status openwebrx codecserver --no-pager
   ```

The installer backs up station configuration under /var/backups/owrx-upgrade.*, uses an indexed local APT repository, retains eligible installed newer/held packages, handles the matched SatDump main/data migration and checks runtime requirements. Keep working private DRM codec paths and systemd drop-ins. Ordinary OS dependencies still require accessible configured APT repositories.

## Evidence and limits

Test 7.4 established the native integration, x86-64/ARM64 speech replay, recorded-signal tests, upgrade migration and 600/3600-second multi-client soak baseline. The scrollable sidebar passed all eight reported field checks on the RSP1 station, including plugin and DeepFilterNet operation. At 0 dB input in a controlled 300–2700 Hz speech/noise/tone/impulse experiment, x86-64 DeepFilterNet3 produced about 7.01 dB output SNR and 60 ms algorithm delay at 12 kHz; RNNoise produced about 4.54 dB. These are sample-specific results, not guaranteed on-air gains or sensitivity specifications.

See [acceptance history](docs/advanced/test6-acceptance.zh-CN.md), [signal coverage](docs/advanced/public-signal-coverage.zh-CN.md), [decoder audit](docs/advanced/decoder-reliability-audit.zh-CN.md), [native build notes](docs/advanced/native-decoder-ci.md), and [spectrum/waterfall audit](docs/advanced/spectrum-waterfall-dsp-audit.md). Package completeness is not proof of successful RF decoding for every protocol. SDRplay driver readback is not independent hardware measurement. Whisper requires an external service. TETRA matching-source and software AMBE redistribution review remain open; full CI bundles are not duplicated as public release attachments.

## Upstream and credits

Thanks to the OpenWebRX and OpenWebRX+ maintainers and to the CSDR/PyCSDR, SoapySDR, SatDump, RNNoise, DeepFilterNet, WSJT-X and other decoder projects. This fork is not an official upstream distribution. For upstream documentation see [OpenWebRX+ documentation](https://fms.komkon.org/OWRX/) and the [original setup guide](https://github.com/jketterl/openwebrx/wiki/Setup-Guide). For Advanced-specific bugs, open an issue here with the version, device, relevant logs and reproduction steps.

## License

The OpenWebRX application is licensed under AGPL-3.0; see [LICENSE.txt](LICENSE.txt). Third-party libraries, models and decoders retain their respective licenses and notices. Source pins and build adaptations are in [ci/native-decoders](ci/native-decoders/). Upstream commercial licensing arrangements are not offered by this fork.
