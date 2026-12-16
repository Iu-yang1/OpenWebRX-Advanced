# OpenWebRX-Advanced Docker release candidate

This is a native amd64 Ubuntu 26.04 image, assembled from the exact successful
station bundle produced by Native decoder packages CI. It is not the upstream
OpenWebRX+ Docker image. The application, patched CSDR, RNNoise, DeepFilterNet3,
SatDump and selected decoder packages are installed from the verified manifest.
The stock connector is built at the same pinned commit used by station migration.

## Load and start

Download the successful CI artifact `openwebrx-advanced-docker-amd64-standard`.
Unzip it, verify `SHA256SUMS`, then:

```sh
sha256sum -c SHA256SUMS
docker load -i openwebrx-advanced-amd64.tar.gz
# Use the exact loaded image tag printed by docker load:
export OWRX_IMAGE=openwebrx-advanced:candidate
docker compose -f docker/advanced/compose.yaml up -d
docker compose -f docker/advanced/compose.yaml exec openwebrx openwebrx admin adduser admin
```

Visit http://127.0.0.1:8073. The initial port is bound to loopback; set OWRX_BIND
to a LAN interface address or 0.0.0.0 only when intended. Set authentication and
receiver permissions before exposing the receiver publicly. Existing data volume
survives image replacement. Back it up before version upgrades; do not run two
instances against the same writable volume.

## USB radios on a Linux Docker host

```sh
# Set OWRX_USB_GID to the numeric group that owns the host USB device nodes.
docker compose -f docker/advanced/compose.yaml -f docker/advanced/compose.usb.yaml up -d
docker compose -f docker/advanced/compose.yaml exec openwebrx SoapySDRUtil --find
```

Host udev permissions and USB passthrough must be configured; no privileged
container is needed for ordinary USB access. RTL-SDR, Airspy R2/Mini, HF+,
HackRF and SoapyRemote drivers are installed. SDRplay requires the manufacturer's
API library/service and compatible SoapySDRPlay3 plugin, supplied by the operator
under the applicable license; use a locally extended image or a Linux host
running a compatible SoapyRemote server. These proprietary components are not
included. Docker Desktop on Windows does not automatically pass USB devices;
a Linux VM with USB passthrough or network SDR is recommended.

## Build from the verified station bundle

Extract the matching native CI tar.gz into a directory named station (with
manifest.json, SHA256SUMS, packages/ at its root), then from the repository root:

```sh
docker buildx build --platform linux/amd64 --load \
  --build-context station=./station -f docker/advanced/Dockerfile \
  --build-arg OWRX_VARIANT=standard -t openwebrx-advanced:candidate .
```

The standard candidate excludes TETRA and software AMBE packages already
marked for redistribution review. Other dependencies remain subject to the
release license/source audit; no GHCR public publication is authorized by
this build. For private local use only, if entitled to use the supplied
components, build with `--build-arg OWRX_VARIANT=full-local`; it includes the
verified full bundle and starts the local software codecserver. It does not
include the proprietary SDRplay API or an external Whisper server.
Only amd64 full-bundle artifacts are currently produced; ARM64 requires a
separate native package pipeline, not emulation of amd64 packages.

CI validates installed versions, real native DSP inference, driver registration,
HTTP startup without hardware, administrator creation, volume persistence,
and graceful stop/restart. Physical radio/USB reception and public redistribution
are separate acceptance items.
