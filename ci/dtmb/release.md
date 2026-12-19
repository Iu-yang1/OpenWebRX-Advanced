## Map tracks and receiver gain controls

- APRS, AIS and ADS-B tracks on Leaflet and Google Maps. Up to 128 recent positions per target are kept in memory until expiry or server restart.
- Bilingual Airspy and SDRplay quick controls with advanced manual settings. R2/Mini automatic mode combines LNA/MIX hardware AGC with peak-based VGA adjustment. Select Fully automatic to replace a saved manual setting.
- SDRplay presets adjust IF only. HF+ uses its native AGC. Synthetic tests do not establish RF performance on a particular antenna or receiver.
- Refresh the browser after upgrading. Install all three packages from the matching update archive to include the new connector.
- Known limitations: the short 546 MHz RSP1 field capture did not achieve sustained FEC or usable TS. GPU parity, all broadcast codecs and 24-hour reception have not been verified.

## Docker Full-local · Linux amd64

[GitHub Container Registry](https://github.com/Iu-yang1/OpenWebRX-Advanced/pkgs/container/openwebrx-advanced) · tags `v2.4.2` and `latest`

```sh
docker pull ghcr.io/iu-yang1/openwebrx-advanced:v2.4.2
tar -xzf docker-config-v2.4.2.tar.gz
OWRX_IMAGE=ghcr.io/iu-yang1/openwebrx-advanced:v2.4.2 docker compose up -d
```

For offline use, extract the same config archive, run `docker load -i openwebrx-advanced-v2.4.2-amd64.tar.gz` and then `docker compose up -d`. See the bundled README for device access. The default HTTP port is 8073.

## Native packages · amd64

For Ubuntu 26.04 extract `openwebrx-v2.4.2-resolute-amd64.tar.gz` into an empty directory and run `sudo bash install.sh` there. The two update archives contain the application, DTMB and native DSP packages plus native DSP sources for existing Bookworm or Resolute stations.

Verify downloads against SHA256SUMS. Before upgrading, back up configuration and data. To roll back, restore the prior packages or image and matching backup.
