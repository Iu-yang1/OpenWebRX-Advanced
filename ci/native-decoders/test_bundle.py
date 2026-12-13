import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from bundle import assemble, sha
from stream_probe import probe_stream

class TestBundle(unittest.TestCase):
    def test_complete_assembly_and_reject_corrupt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inputs = root / "inputs"
            group = inputs / "resolute-amd64-test"
            system = inputs / "resolute-amd64-system"
            app = inputs / "application"
            for p in (group, system, app):
                p.mkdir(parents=True)
            target = {"architecture": "amd64"}
            lock = dict(target=target, bundlePackages={"test": ["decoder-test"]},
                        systemPackages=[], features={"test": "test"}, pending={})
            def make_deb(name, folder):
                src = root / ("src-" + name)
                (src / "DEBIAN").mkdir(parents=True)
                (src / "DEBIAN/control").write_text(
                    f"Package: {name}\nVersion: 1.0\nArchitecture: all\n"
                    "Maintainer: Test <test@example.org>\nDescription: test fixture\n")
                path = folder / (name + "_1.0_all.deb")
                subprocess.run(["dpkg-deb", "--build", str(src), str(path)], check=True)
                return path
            binary = make_deb("decoder-test", group)
            make_deb("openwebrx", app)
            for folder, name in ((group, "test"), (system, "system")):
                (folder / "build-report.json").write_text(json.dumps(
                    dict(target=target, group=name, smoke="passed")))
                (folder / "SHA256SUMS").write_text(
                    f"{sha(binary)}  {binary.name}\n" if name == "test" else "")
            output = root / "bundle"
            result = assemble(inputs, output, lock)
            self.assertTrue(result["complete"])
            self.assertEqual(set(result["packages"]), {"decoder-test", "openwebrx"})
            subprocess.run(["bash", "-n", str(output / "install.sh")], check=True)
            subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd=output, check=True)
            binary.write_bytes(b"corrupt")
            with self.assertRaisesRegex(ValueError, "checksum"):
                assemble(inputs, root / "bad", lock)

    def test_probe_detects_early_exit(self):
        import sys
        with self.assertRaises(RuntimeError):
            probe_stream([sys.executable, "-c", "import sys; sys.exit(0)"], rate=48000, seconds=0.3)

    def test_probe_accepts_consuming_pipe(self):
        import sys
        probe_stream([sys.executable, "-c", "import os\nwhile os.read(0, 65536): pass"],
                     rate=48000, seconds=1)
