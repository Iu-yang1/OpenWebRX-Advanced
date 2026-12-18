# DTMB 546 MHz offline equalization and soft-decision trials

Use the pinned OnAir checkout a63c3a8ebfda912c4a1ed52c003ed4c94224dbee and
a scratch build directory. The receiver installed by package.sh is unchanged.

```sh
# Start at the root of OpenWebRX-Advanced.
scripts="$PWD/ci/dtmb"
mkdir -p /tmp/dtmb-trials
cd /tmp/dtmb-trials
bash "$scripts/build.sh" /path/to/onair lab
python3 "$scripts/soft_replay.py" /path/to/unpacked-capture > trials.csv
```

The input directory contains capture.json and samples.iq from a centred CF32
10 MS/s recording with 8 MHz channel width. Only test known I/Q orientation.
The lab uses synchronous CPU decoding, bypasses failure throttling and disables
the FEC-triggered mirror probe so all variants process the same orientation.
The control shares these changes. Standard reception keeps its worker pool,
mirror recovery and load shedding. Do not use lab wall time for throughput.

| Switch | Experiment |
| --- | --- |
| CONTROL | Existing demapper and equalizer with the common lab settings |
| SMOOTH | Rotate previous taps to the new header phase by complex correlation, blend 5% current estimate, and clean at 0.3 times tap variance. Use only for OFDM body equalization. |
| WEIGHT | Weight the gain estimate by inverse per-carrier variance. |
| LOGMAP | Compute exact 16QAM Gray bit log-likelihoods with Gaussian noise, separately on each axis. |
| BOX | Use OnAir's check-node correction and normalized min-sum factor 0.8 instead of 0.6. |

Each switch is enabled by presence of the corresponding DTMB_LAB_ variable.
The Python driver clears inherited switches before each comparison. MER is
the median of telemetry snapshots with a recognized constellation. It is
decision-directed and can rise without a single valid packet. FEC counts are
the last periodic snapshot and can exclude data flushed at EOF. Packet counts
and SHA-256 cover the full TS after flush. Zero output is a valid measurement
for this experiment. Use field_replay.py for a pass/fail test of TS acquisition.

For a synthetic comparison, use replay and fixture.ts from the standard
build.sh test target. Run both commands against the same seekable input.

```sh
./replay 8 12 explicit 2 2 2 1 445 -0.7 -15 86 < fixture.ts > signal.iq
export DTMB_LAB_FIXED_IQ=1 DTMB_LAB_ALL=1
unset DTMB_LAB_SMOOTH DTMB_LAB_WEIGHT DTMB_LAB_LOGMAP DTMB_LAB_BOX
./dtmb-lab 10000000 8 4 0 0 < signal.iq > control.ts 2>control.log
DTMB_LAB_SMOOTH=1 ./dtmb-lab 10000000 8 4 0 0 < signal.iq > smooth.ts 2>smooth.log
python3 "$scripts/check_ts.py" fixture.ts control.ts
python3 "$scripts/check_ts.py" fixture.ts smooth.ts
```

## Measured controls

One 10 MS/s 546 MHz RSP1 capture, 30,000,000 CF32 samples, SI 16 (16QAM,
rate 0.8, IL2), PN945, 3780 carriers. No raw capture is included.

In successive one-second intervals the negative-frequency half of the
occupied band was 8.18, 8.14 and 8.12 dB stronger than the positive half.
These are received powers, including noise and interference. This measurement
cannot distinguish antenna location, propagation and frontend response.

Reproduce with NumPy from the capture directory.

```python
import numpy as np
iq = np.memmap("samples.iq", dtype="<c8", mode="r")
for offset in range(0, len(iq) - 9_999_999, 10_000_000):
    block = iq[offset:offset + 10_000_000].reshape(-1, 10000)
    power = np.mean(abs(np.fft.fft(block, axis=1))**2, axis=0)
    p = np.fft.fftshift(power)
    print(10*np.log10(p[1220:5000].mean()/p[5000:8780].mean()))
```

Single deterministic replay, 445 Hz CFO, −0.7 ppm, −15 dB echo at 86 samples.
The table counts non-null output packets matching the source fixture,
including repetitions. No unmatched non-null packets were observed.

| C/N (dB) | Control | SMOOTH |
| --- | ---: | ---: |
| 11.8 | 20056 | 20600 |
| 12.0 | 22868 | 22904 |
| 12.2 | 23032 | 23032 |

The 12.2 dB outputs are byte-identical. These measurements do not establish
a sensitivity threshold or demonstrate recovery in the field.

[Field results](dtmb-546/field.csv) and [noise-free results](dtmb-546/clean.csv)
were obtained with the synchronous lab build. All eight field trials returned
zero packets and no TS lock. The control MER median was 6.65 dB and SMOOTH
reached 10.21 dB. LOGMAP and BOX did not restore a valid codeword. Each
noise-free replay returned 23,032 packets with the same SHA-256. No change
to the default demodulator is justified by these measurements alone.
