"""Replay an unpacked centred CF32 recording without putting field IQ in Git."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

parser = argparse.ArgumentParser()
parser.add_argument("capture", type=Path)
parser.add_argument("receiver", type=Path)
parser.add_argument("--tracking-only", action="store_true", help="test SI and centre retention separately from TS delivery")
args = parser.parse_args()
metadata = json.loads((args.capture / "capture.json").read_text())
iq = args.capture / "samples.iq"
if metadata["format"] != "CF32" or metadata["samples"] * 8 != iq.stat().st_size:
    sys.exit("Expected a complete CF32 IQ recording")
rate = int(metadata["sample_rate_hz"])
width = int(metadata["bandwidth_hz"] / 1e6)
with iq.open("rb") as source:
    run = subprocess.run([args.receiver.resolve(), str(rate), str(width), "4", "0", "0"],
                         stdin=source, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
lines = run.stderr.decode().splitlines()
locks = [line for line in lines if line.startswith("Lock ")]
metrics = [json.loads(line[8:]) for line in lines if line.startswith("metrics ")]
if not locks or not metrics:
    sys.exit("No receiver telemetry")
last = metrics[-1]
cfo = float(re.search(r"CFO ([-+.0-9]+) Hz", locks[-1]).group(1))
packets = len(run.stdout) // 188
aligned = len(run.stdout) % 188 == 0 and all(b == 0x47 for b in run.stdout[::188])
tracked = last[8] >= 0 and abs(cfo) < 54000
decoded = packets > 0 and aligned and any(row[14] for row in metrics)
json.dump(dict(frequency=metadata["frequency"], final_cfo_hz=cfo, tracked=tracked,
               final_profile=last[6:11], packets=packets, decoded=decoded), sys.stdout)
sys.stdout.write("\n")
sys.exit(0 if tracked and (decoded or args.tracking_only) else 1)
