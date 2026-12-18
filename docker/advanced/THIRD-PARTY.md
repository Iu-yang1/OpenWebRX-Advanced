# Third-party software and rights — Full image

The Full candidate installs every package from the exact station bundle, including
TetraRX and the local software AMBE provider. Its package-by-package inventory is
generated from the installed dpkg database, not a hand-maintained list.
See `licenses/packages.json`, the copied original copyright notices and common
license texts, `source-lock.json`, and the same-run native build source artifacts.
An absent copyright file or absent machine-readable License field is explicitly
reported; it must not be treated as an open-source license grant.

| Component | Source/license evidence |
| --- | --- |
| openwebrx-dtmb | [OnAir DTMB](https://github.com/denoflore/onair/tree/a63c3a8ebfda912c4a1ed52c003ed4c94224dbee), GNU GPL v3. Source archive, wrapper and build scripts in /usr/share/doc/openwebrx-dtmb. |
| codecserver-softmbe (0xAF fork) | GPL-3.0-or-later, pinned source [debian/copyright](https://github.com/0xAF/codecserver-softmbe/blob/36be8c05592369fb33390663d71733123a6938db/debian/copyright). |
| mbelib-neo | GPL-2.0-or-later, original ISC notices and separate third-party notices, [pinned source](https://github.com/arancormonk/mbelib-neo/tree/6138cce7091d90e4be9e889ac166006265d3e8fb). |
| TetraRX (dxlaprs-tetra 1.0.20260612) | Exact upstream binary, checksum and homepage in source-lock.json. The dxlAPRS source project has GPL notices, but corresponding source and license for this exact TetraRX binary have not been verified. Do not assign the LoRa source license to this binary by inference. |
| SDRplay vendor API/service | Not distributed; supplied separately by operator under vendor terms. |
| Whisper service | External; not bundled. |

Copyright licensing is separate from any applicable codec patent rights. The
operator has approved the Full image as the release target; that approval does
not constitute a third-party copyright or patent grant. Public registry release
must have the applicable permissions and corresponding source obligations satisfied.
The candidate build and its acceptance artifacts are not a declaration that all
redistribution requirements are satisfied.

DTMB private FFmpeg 7.1.2 (GPL v2 or later, libx264 enabled) uses the
[AVS+ and DRA patch](https://github.com/maliwen2015/ffmpeg_cavs_dra/tree/eb94ceb887b47b6ecfbda9da43273dd65246df1e)
(MIT). Source archive, patch, license texts and build script are installed in
`/usr/share/doc/openwebrx-dtmb/codecs`. libx264 is supplied by the distribution
(GPL, see the installed package copyright). Software licenses do not grant
separate patent rights.

The private FFmpeg build also links [davs2](https://github.com/pkuvcl/davs2/tree/b41cf117452e2d73d827f02d3e30aa20f1c721ac)
(GPL v2 license text) and [uavs3d](https://github.com/uavs3/uavs3d/tree/0e20d2c291853f196c68922a264bcd8471d75b68)
(BSD 3-clause). Both source archives and COPYING files are included under
`/usr/share/doc/openwebrx-dtmb/codecs`. Broadcast profile and patent licensing
must be evaluated separately for distribution.
