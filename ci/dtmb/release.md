## Receiver UI and Chinese localization

- Switch between English and Simplified Chinese without restarting the receiver. Settings, maps and login pages share the saved preference.
- Includes updated receiver controls and a local Noto Sans CJK SC subset for offline use.
- Localizes device settings, plugin controls and known server errors. Original errors remain available in tooltips or English. External plugins can provide their own labels with data-zh-cn and Plugins.localize(element).
- External content, vendor logs and unrecognized exceptions can still contain original text. DTMB reception algorithms are unchanged from v2.3.0.
- Known limitations: the short 546 MHz RSP1 field capture did not achieve sustained FEC or usable TS. GPU parity, all broadcast codecs and 24-hour reception have not been verified.

## Docker Full-local · Linux amd64

[GitHub Container Registry](https://github.com/Iu-yang1/OpenWebRX-Advanced/pkgs/container/openwebrx-advanced) · tags `v2.4.0` and `latest`

```sh
docker pull ghcr.io/iu-yang1/openwebrx-advanced:v2.4.0
tar -xzf docker-config-v2.4.0.tar.gz
OWRX_IMAGE=ghcr.io/iu-yang1/openwebrx-advanced:v2.4.0 docker compose up -d
```

For offline use, extract the same config archive, run `docker load -i openwebrx-advanced-v2.4.0-amd64.tar.gz` and then `docker compose up -d`. See the bundled README for device access. The default HTTP port is 8073.

## Native packages · amd64

For Ubuntu 26.04 extract `openwebrx-v2.4.0-resolute-amd64.tar.gz` into an empty directory and run `sudo bash install.sh` there. The two update archives contain only the application and DTMB packages for existing Bookworm or Resolute stations.

Verify downloads against SHA256SUMS. Before upgrading, back up configuration and data. To roll back, restore the prior packages or image and matching backup.
