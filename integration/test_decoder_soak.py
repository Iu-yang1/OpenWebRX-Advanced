"""Bounded native concurrent pipe stress. No physical SDR or WebSocket clients."""
from concurrent.futures import ThreadPoolExecutor
import gc
import os
from pathlib import Path
import sys
import threading
import time
import unittest

import numpy as np
from pycsdr.modules import ExecModule
from pycsdr.types import Format
from test_native_receiver import transfer


def resources():
    pid = os.getpid()
    return (len(list(Path("/proc/self/fd").iterdir())),
            len(list(Path("/proc/self/task").iterdir())),
            set(Path(f"/proc/self/task/{pid}/children").read_text().split()))


class TestDecoderSoak(unittest.TestCase):
    def test_concurrent_exec_repeated_pcm(self):
        duration = int(os.getenv("OWRX_SOAK_SECONDS", "120"))
        workers = 4
        gate = threading.Barrier(workers)
        before = resources()

        def exercise(index):
            rng = np.random.default_rng(index + 2026)
            count = 0
            gate.wait(timeout=15)
            start = time.monotonic()
            while time.monotonic() - start < duration:
                samples = rng.integers(-32768, 32767, 8192, dtype=np.int16)
                module = ExecModule(Format.SHORT, Format.SHORT, ["cat"])
                result = transfer(module, Format.SHORT, samples, np.int16)
                np.testing.assert_array_equal(result, samples)
                del module
                count += 1
                time.sleep(0.1)
            return count

        with ThreadPoolExecutor(max_workers=workers) as pool:
            counts = list(pool.map(exercise, range(workers)))
        gc.collect()
        time.sleep(2)
        after = resources()
        print({"duration_seconds": duration, "pipelines": workers,
               "cycles": counts, "resources_before": before,
               "resources_after": after}, flush=True)
        self.assertTrue(all(n > 0 for n in counts))
        self.assertEqual(after[2], before[2], "unreaped child processes")
        self.assertLessEqual(after[0], before[0] + 2, "file descriptor growth")
        self.assertLessEqual(after[1], before[1] + 2, "native thread growth")
