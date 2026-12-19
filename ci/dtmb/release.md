## Receiver layout and theme fixes

- Rebuilt v2.4.1 with equal REC/PIC buttons for the 0xAF screenshot plugin. Existing v2.4.1 users can install the revised openwebrx package (1.2.133+advanced.v2.4.1-1) or pull the image again and recreate the container.

- Fit translated toolbar and plugin labels. Reflow zoom and recording controls on narrow screens.
- Apply live theme changes to navigation, plugins, receiver controls and DTMB menus.
- Upgrade directly from v2.4.0 using the matching update archive or image below. Preserve existing volumes and settings. Hard-refresh the browser after upgrading.
- The screenshot plugin layout is covered by a Chromium regression test. Custom plugin styles may differ. No DSP changes.
- Known limitations: the short 546 MHz RSP1 field capture did not achieve sustained FEC or usable TS. GPU parity, all broadcast codecs and 24-hour reception have not been verified.

## Docker Full-local · Linux amd64

[GitHub Container Registry](https://github.com/Iu-yang1/OpenWebRX-Advanced/pkgs/container/openwebrx-advanced) · tags `v2.4.1` and `latest`

```sh
docker pull ghcr.io/iu-yang1/openwebrx-advanced:v2.4.1
tar -xzf docker-config-v2.4.1.tar.gz
OWRX_IMAGE=ghcr.io/iu-yang1/openwebrx-advanced:v2.4.1 docker compose up -d
```

For offline use, extract the same config archive, run `docker load -i openwebrx-advanced-v2.4.1-amd64.tar.gz` and then `docker compose up -d`. See the bundled README for device access. The default HTTP port is 8073.

## Native packages · amd64

For Ubuntu 26.04 extract `openwebrx-v2.4.1-resolute-amd64.tar.gz` into an empty directory and run `sudo bash install.sh` there. The two update archives contain only the application and DTMB packages for existing Bookworm or Resolute stations.

Verify downloads against SHA256SUMS. Before upgrading, back up configuration and data. To roll back, restore the prior packages or image and matching backup.
