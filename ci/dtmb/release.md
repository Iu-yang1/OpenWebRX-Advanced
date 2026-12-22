## Airspy automatic gain, background APRS and DTMB streaming

- Airspy R2 and Mini now adjust LNA, MIX and VGA together using the 22-step linearity table. Select **Fully automatic** to replace a saved manual selection. Separate hardware AGC and manual controls remain available.
- With services and Packet enabled, an in-band packet dial can keep the receiver running after the last viewer leaves. Existing schedules take precedence. Unattended Airspy reception uses the station's profile or device gain, defaulting to automatic. Set station gain to auto for unattended automatic control.
- DTMB can read IQ directly from the advanced connector. Short socket writes are retried. Synthetic replay produced identical TS for file and fragmented TCP input.
- Field performance on the reported R2 station, sustained 546 MHz reception and 24-hour operation remain unverified.
- Install all three packages in the matching update archive and refresh the browser. Back up configuration and data before upgrading.

## Docker Full-local · Linux amd64

[GitHub Container Registry](https://github.com/Iu-yang1/OpenWebRX-Advanced/pkgs/container/openwebrx-advanced) · tags `v2.4.3` and `latest`

```sh
docker pull ghcr.io/iu-yang1/openwebrx-advanced:v2.4.3
tar -xzf docker-config-v2.4.3.tar.gz
OWRX_IMAGE=ghcr.io/iu-yang1/openwebrx-advanced:v2.4.3 docker compose up -d
```

For offline use, extract the same config archive, run `docker load -i openwebrx-advanced-v2.4.3-amd64.tar.gz` and then `docker compose up -d`. See the bundled README for device access. The default HTTP port is 8073.

## Native packages · amd64

For Ubuntu 26.04 extract `openwebrx-v2.4.3-resolute-amd64.tar.gz` into an empty directory and run `sudo bash install.sh` there. The two update archives contain the application, DTMB and native DSP packages plus native DSP sources for existing Bookworm or Resolute stations.

Verify downloads against SHA256SUMS. Before upgrading, back up configuration and data. To roll back, restore the prior packages or image and matching backup.
