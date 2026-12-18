"""Require recovered non-null TS packets to match the transmitted fixture."""
import sys
from pathlib import Path

def packets(path):
    data = Path(path).read_bytes()
    assert len(data) % 188 == 0
    for i in range(0, len(data), 188):
        p = data[i:i+188]
        assert p[0] == 0x47
        if (p[1] & 31, p[2]) != (31, 255):
            yield p

expected = set(packets(sys.argv[1]))
actual = list(packets(sys.argv[2]))
assert len(actual) >= 100, len(actual)
matched = sum(p in expected for p in actual)
print(sys.argv[2], matched, len(actual), flush=True)
assert matched / len(actual) >= 0.99
