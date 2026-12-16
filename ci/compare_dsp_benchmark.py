"""Compare identical seeded workloads on one runner, without a speed gate."""
import json
import sys
from pathlib import Path


def compare(before, after):
    result = {}
    for key in ("wide_if", "reference_fft"):
        a, b = before["results"][key], after["results"][key]
        for field in ("frames", "samples_per_frame", "sample_rate"):
            if a[field] != b[field]:
                raise ValueError("Benchmark workload mismatch: " + field)
        result[key] = {"before": a, "after": b,
                       "wall_speedup": a["wall_rtf"]/b["wall_rtf"],
                       "cpu_speedup": a["cpu_rtf"]/b["cpu_rtf"],
                       "p95_speedup": a["p95_ms"]/b["p95_ms"]}
    return {"baseline":"f0245624635ab73135a94a6746d84efbfc4bdfd9",
            "platform":after["platform"],"seed":after["seed"],"comparison":result}


if __name__ == "__main__":
    before, after = (json.loads(Path(p).read_text(encoding="utf-8")) for p in sys.argv[1:3])
    Path(sys.argv[3]).write_text(json.dumps(compare(before,after),indent=2),encoding="utf-8")
