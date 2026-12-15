"""Compare pinned baseline and current aislop JSON without masking existing debt."""
import collections
import json
from pathlib import Path
import sys


def read(path):
    report = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(report.get("diagnostics"), list):
        raise ValueError(f"No valid diagnostics array: {path}")
    return report


def key(item):
    return tuple(item.get(name, "") for name in ("filePath", "engine", "rule", "severity", "message"))


def compare(base, head):
    before = collections.Counter(key(item) for item in base["diagnostics"])
    after = collections.Counter(key(item) for item in head["diagnostics"])
    fields = ("filePath", "engine", "rule", "severity", "message")
    def serialize(counter):
        return [dict(zip(fields, item), count=count) for item, count in sorted(counter.items())]
    return {"baseline": base.get("summary"), "current": head.get("summary"),
            "introduced": serialize(after - before), "resolved": serialize(before - after)}


def main():
    delta = compare(read(sys.argv[1]), read(sys.argv[2]))
    Path(sys.argv[3]).write_text(json.dumps(delta, indent=2) + "\n")
    print(json.dumps(delta, indent=2))
    if any(item["severity"] == "error" for item in delta["introduced"]):
        sys.exit(1)


if __name__ == "__main__":
    main()
