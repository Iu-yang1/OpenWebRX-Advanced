"""Report sampled 546 MHz lock boundaries separately from real-time overruns."""
import csv
from pathlib import Path


def boundary(rows):
    # Require every higher sampled C/N to remain clean too.
    clean = None
    for row in sorted(rows, key=lambda r: float(r["cn"]), reverse=True):
        if not int(row["packets"] or 0) or any(int(row[k] or 0) for k in ("bad", "dropped", "skipped")):
            break
        clean = float(row["cn"])
    return clean


with Path("performance.csv").open() as stream:
    samples = list(csv.DictReader(stream))
with Path("thresholds.csv").open("w", newline="") as output:
    writer = csv.writer(output)
    writer.writerow(["profile", "requested", "actual", "native_db", "receiver_db", "delta_db", "status"])
    for mode in sorted({r["requested_backend"] for r in samples}):
        pairs = [r for r in samples if r["profile"] == "546" and r["requested_backend"] == mode
                 and r["algorithm"] in ("native", "receiver")]
        backends = {r["actual_backend"] for r in pairs}
        limits = [boundary([r for r in pairs if r["algorithm"] == algo]) for algo in ("native", "receiver")]
        delta = None
        if None not in limits and len(backends) == 1 and backends <= {"CPU", "GPU"}:
            delta = round(limits[1] - limits[0], 2)
        status = "inconclusive"
        if delta is not None and all(12 <= v <= 14 for v in limits):
            status = "within grid tolerance" if delta <= 0.2 else "regression"
        writer.writerow([546, mode, "+".join(sorted(backends)), *limits, delta, status])
