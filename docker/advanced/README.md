# OpenWebRX-Advanced Docker release candidate

This is a native amd64 Ubuntu 26.04 image, assembled from the exact successful
station bundle produced by Native decoder packages CI. It is not the upstream
OpenWebRX+ Docker image. The application, patched CSDR, RNNoise, DeepFilterNet3,
SatDump and all station-bundle decoder packages are installed from the verified manifest.
The stock connector is built at the same pinned commit used by station migration.

## Load and start

Download the successful CI artifact `openwebrx-advanced-docker-amd64-full`.
Unzip it (the archive includes both Compose files), verify `SHA256SUMS`, then:

```sh
sha256sum -c SHA256SUMS
docker load -i openwebrx-advanced-amd64.tar.gz
# Use the exact loaded image tag printed by docker load:
export OWRX_IMAGE=openwebrx-advanced:full-candidate
docker compose -f compose.yaml up -d
docker compose -f compose.yaml exec -u openwebrx openwebrx openwebrx admin adduser admin
```

Visit http://127.0.0.1:8073 on the host, or use the Docker host's LAN address
from another computer. Compose publishes TCP 8073 on all IPv4 interfaces by
default (OWRX_BIND=0.0.0.0). Set OWRX_BIND=127.0.0.1 for host-only access. Set authentication and
receiver permissions before exposing the receiver publicly. Existing data volume
survives image replacement. Back it up before version upgrades; do not run two
instances against the same writable volume.

## Browser access from another computer

On the Docker host, run `docker compose port openwebrx 8073`. A result
of `127.0.0.1:8073` accepts connections from that host only. To bind to one
LAN interface, set `OWRX_BIND=192.168.1.50` in the Compose project's .env file,
substituting the actual LAN address of the Docker host. Run
`docker compose up -d` in the same project and open
`http://192.168.1.50:8073/` from the client. Use the published port when
OWRX_PORT is customized. A plain restart does not change port mappings.

Check the application independently with
`docker compose exec openwebrx curl -fsS -o /dev/null -w '%{http_code}' http://127.0.0.1:8073/`.
If the internal HTTP check works, verify the host port mapping, host firewall
and VM networking. SDRplay support is a separate receiver configuration step.

## USB radios on a Linux Docker host

```sh
# Set OWRX_USB_GID to the numeric group that owns the host USB device nodes.
docker compose -f compose.yaml -f compose.usb.yaml up -d
docker compose -f compose.yaml exec -u openwebrx openwebrx SoapySDRUtil --find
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
  --build-arg OWRX_VARIANT=full-local -t openwebrx-advanced:full-candidate .
```

The Full candidate is the requested main release target. It contains TetraRX
and the local software AMBE provider, which starts automatically. The optional
`standard` build remains available. The proprietary SDRplay API and external
Whisper server are not included. See THIRD-PARTY.md and the exported
package-level license archive and source-lock file. The exact TetraRX binary
source/license and applicable codec rights remain explicitly identified review
items; public registry publication is not claimed by candidate CI.
Only amd64 full-bundle artifacts are currently produced; ARM64 requires a
separate native package pipeline, not emulation of amd64 packages.

CI validates installed versions, real native DSP inference, driver registration,
HTTP startup without hardware, administrator creation, volume persistence,
and graceful stop/restart. Physical radio/USB reception and public redistribution
are separate acceptance items.

## Migration from existing OpenWebRX+ containers

Keep the existing bind mounts for /etc/openwebrx and /var/lib/openwebrx.
Back up both before changing the image. The entrypoint starts as root solely
to migrate ownership of the default station data tree, then drops to openwebrx
before starting the receiver and codecserver. Existing users.json is preserved
and kept at mode 0600. Missing accounts must be created explicitly; no default
password is generated. Custom data directories require operator-managed ownership.
Do not use docker exec as root for account administration:
```sh
docker exec -u openwebrx owrx openwebrx admin listusers --all
docker exec -it -u openwebrx owrx openwebrx admin adduser admin
```

Airspy R2/Mini (1d50:60a1): install this persistent rule on the **Linux host**,
not inside the container. This example permits local users to access the radio;
on shared hosts use a dedicated group and MODE="0660" instead.
```sh
sudo tee /etc/udev/rules.d/99-airspy.rules <<'EOF'
SUBSYSTEM=="usb", ATTR{idVendor}=="1d50", ATTR{idProduct}=="60a1", MODE="0666"
EOF
sudo udevadm control --reload-rules
sudo udevadm trigger --subsystem-match=usb --attr-match=idVendor=1d50 --attr-match=idProduct=60a1
sudo udevadm settle
docker exec -u openwebrx owrx SoapySDRUtil --find="driver=airspy"
```
Keep /dev/bus/usb mapped and the c 189:* rmw device rule. A successful root
enumeration but failed openwebrx enumeration indicates host node permissions,
not a missing driver. Host udev rules survive image replacement.

## Airspy gain migration
The receiver stores explicit runtime gain selections per configured SDR ID in
the station data volume. Linearity and Sensitivity use the official libairspy
0–21 lookup tables; Free uses individual stage indices. Hardware Auto uses
native LNA/MIX AGC and initializes a zero VGA to index 10 (a fixed starting
point, not a measured optimum). Cached stage values are not real-time AGC
register readings. Independent LNA/MIX AGC requires driver support and is not
provided by the stock SoapyAirspy gain-mode API.
