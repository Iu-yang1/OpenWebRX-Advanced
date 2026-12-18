"""Paired CPU tests for a centred 546 MHz CF32 capture. CSV counters are last telemetry snapshots."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile

parser = argparse.ArgumentParser()
parser.add_argument("capture", type=Path)
parser.add_argument("--binary", type=Path, default=Path("dtmb-lab"))
options = parser.parse_args()
meta = json.loads((options.capture / "capture.json").read_text())
iq = options.capture / "samples.iq"
if (meta["format"] != "CF32" or iq.stat().st_size != meta["samples"] * 8
        or meta["sample_rate_hz"] != 10e6 or meta["bandwidth_hz"] != 8e6):
    sys.exit("Expected complete 10 MS/s CF32 samples of an 8 MHz channel")
env = {k: v for k, v in os.environ.items() if not k.startswith("DTMB_LAB_")}
env.update(DTMB_LAB_ALL="1", DTMB_LAB_FIXED_IQ="1")
writer = csv.writer(sys.stdout)
writer.writerow(["mode", "median_mer_db", "good", "bad", "dropped", "skipped", "packets", "locked", "ts_sha256"])
for flags in ("", "WEIGHT", "SMOOTH", "SMOOTH WEIGHT", "LOGMAP", "BOX",
              "SMOOTH WEIGHT LOGMAP", "SMOOTH WEIGHT LOGMAP BOX"):
    variant = dict(env, **{"DTMB_LAB_" + key: "1" for key in flags.split()})
    with iq.open("rb") as src, tempfile.TemporaryFile() as ts:
        result = subprocess.run([options.binary.resolve(), "10000000", "8", "4", "0", "0"],
                                stdin=src, stdout=ts, stderr=subprocess.PIPE, env=variant, check=True)
        rows = [json.loads(line[8:]) for line in result.stderr.splitlines() if line.startswith(b"metrics ")]
        if not rows:
            sys.exit("No telemetry for " + flags)
        last = rows[-1]
        mer = [r[1] for r in rows if r[8] >= 0]
        size = ts.tell()
        ts.seek(0)
        digest = hashlib.sha256()
        while block := ts.read(188 * 4096):
            if len(block) % 188 or any(b != 0x47 for b in block[::188]):
                sys.exit("TS packet alignment error")
            digest.update(block)
        writer.writerow([flags or "CONTROL", statistics.median(mer) if mer else "",
                         last[2], last[3], last[4], last[12], size // 188,
                         int(any(r[14] for r in rows)), digest.hexdigest() if size else ""])
        sys.stdout.flush()
