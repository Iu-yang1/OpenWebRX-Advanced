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

    def test_installer_softmbe_configuration(self):
        # Exercise the actual installer fragment without modifying /etc or systemd.
        source = (Path(__file__).resolve().parent / "install.sh").read_text()
        fragment = source.split("# Configure the software AMBE provider idempotently without replacing other devices.\n", 1)[1].split("if [[ $packages_only == --packages-only ]]; then\n", 1)[0]
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "codecserver.conf"
            original = "[server:unixdomainsockets]\n#socket=/tmp/codecserver.sock\n"
            config.write_text(original)
            fragment = fragment.replace("codecconf=/etc/codecserver/codecserver.conf", 'codecconf="$1"')
            for _ in range(2):
                subprocess.run(["bash", "-euc", fragment, "test", str(config)], check=True)
            self.assertEqual(config.read_text(), original + "\n[device:softmbe]\ndriver=softmbe\n")
            self.assertEqual(Path(str(config) + ".pre-advanced-test5").read_text(), original)
            existing = original + "\n[device:softmbe]\ndriver=custom\n"
            config.write_text(existing)
            subprocess.run(["bash", "-euc", fragment, "test", str(config)], check=True)
            self.assertEqual(config.read_text(), existing)


    def test_csdr_package_preflight(self):
        # Check package metadata rather than the stale upstream runtime string.
        source = (Path(__file__).resolve().parent / "install.sh").read_text()
        fragment = source.split("# BEGIN CSDR package preflight\n", 1)[1].split("# END CSDR package preflight", 1)[0]
        fragment = fragment.replace("/usr/bin/python3 -c ", "python3_stub -c ")
        # Mock both the dpkg output and Python import, without touching system packages.
        stub = """dpkg-query() { printf '%s' "$MOCK_METADATA"; }
python3_stub() { echo 'CSDR embedded version: 0.18.2 PyCSDR embedded version: 0.18.2'; }
"""
        import os
        for metadata, ok in (("ii  0.18.45", True),
                             ("ii  0.18.45+advanced.resolute1", True),
                             ("ii  0.18.2", False),
                             ("iU  0.18.45", True),
                             ("iF  0.18.45", True),
                             ("iH  0.18.45", False),
                             ("ii  0.18.450", False)):
            with self.subTest(metadata=metadata):
                result = subprocess.run(["bash", "-euc", stub + fragment],
                    env={**os.environ, "MOCK_METADATA": metadata},
                    capture_output=True, text=True)
                self.assertEqual(result.returncode == 0, ok, result.stderr)
                if ok and metadata.startswith("ii"):
                    self.assertIn("embedded version: 0.18.2", result.stdout)
                elif ok:
                    self.assertNotIn("embedded version:", result.stdout)


    def test_live_service_environment(self):
        from unittest.mock import patch
        from verify_station import service_environment
        with patch("verify_station.subprocess.check_output", return_value="123\n"), \
             patch("verify_station.Path.read_bytes", return_value=b"PATH=/opt/rafael/bin:/usr/bin\0LD_LIBRARY_PATH=/opt/fdk\0PRIVATE_TOKEN=hidden\0"), \
             patch.dict("os.environ", {"PATH": "/usr/bin", "LD_LIBRARY_PATH": "/root/lib"}, clear=True):
            env = service_environment()
            self.assertEqual(env["PATH"], "/opt/rafael/bin:/usr/bin")
            self.assertEqual(env["LD_LIBRARY_PATH"], "/opt/fdk")
            self.assertNotIn("PRIVATE_TOKEN", env)
