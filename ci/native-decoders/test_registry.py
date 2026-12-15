import ast
import json
from pathlib import Path
import re
import unittest
import tempfile
from compat import insert_asio_include, replace_required, port_dump1090, port_digiham

ROOT = Path(__file__).resolve().parents[2]
LOCK = json.loads((ROOT / "ci/native-decoders/sources.json").read_text())


class TestDecoderRegistry(unittest.TestCase):
    def test_all_optional_features_classified(self):
        source = (ROOT / "owrx/feature.py").read_text()
        optional = source.split("# optional features and their requirements", 1)[1].split("    }", 1)[0]
        features = set(re.findall(r'^\s*"([^"]+)":', optional, re.M))
        self.assertEqual(features, set(LOCK["features"]))
        for key, group in LOCK["features"].items():
            for value in group.split("+"):
                self.assertIn(value, {*LOCK["groups"], "system", "pending", "external"}, key)

    def test_pinned_sources(self):
        specs = LOCK["core"] + [s for g in LOCK["groups"].values() for s in g] + LOCK["dspNativeSources"] + [LOCK["deepfilterNativeSource"]]
        self.assertEqual(len({s[0] for s in specs}), len(specs))
        for name, repo, sha in specs:
            self.assertRegex(repo, r"^[\w.-]+/[\w.-]+$")
            self.assertRegex(sha, r"^[0-9a-f]{40}$")
        self.assertTrue(set(LOCK["needsCore"]) <= set(LOCK["groups"]))
        self.assertEqual(LOCK["target"]["csdr"], "0.18.45")
        self.assertEqual(LOCK["target"]["python"], "3.14")

    def test_installed_held_package_verification(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from unittest.mock import patch
        from subprocess import CompletedProcess
        from verify_station import verify_packages

        for status, installed, minimum, ok in (
            ("ii ", "0.1.1+advanced.resolute1", "0.1.1+advanced.resolute1", True),
            ("hi ", "0.2.0", "0.1.1+advanced.resolute1", True),
            ("hi ", "0.1.1", "0.2.0", False),
            ("hiR", "0.2.0", "0.1.1", False),
            ("iU ", "0.2.0", "0.1.1", False),
            ("iF ", "0.2.0", "0.1.1", False),
        ):
            with self.subTest(status=status, installed=installed):
                manifest = {"packages": {"python3-js8py": {"version": minimum}}}
                import subprocess
                real_run = subprocess.run

                def command(args, **kwargs):
                    if args[0] == "dpkg-query":
                        return CompletedProcess(args, 0, status + " " + installed)
                    return real_run(args, **kwargs)

                with patch("verify_station.subprocess.run", side_effect=command), redirect_stdout(StringIO()):
                    if ok:
                        verify_packages(manifest)
                    else:
                        with self.assertRaises(SystemExit):
                            verify_packages(manifest)

    def test_builder_parses(self):
        ast.parse((ROOT / "ci/native-decoders/build.py").read_text())
        ast.parse((ROOT / "ci/native-decoders/deepfilter_native.py").read_text())

    def test_required_compatibility_anchor(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.cc"
            path.write_text("old")
            replace_required(path, "old", "new")
            self.assertEqual(path.read_text(), "new")
            with self.assertRaises(ValueError):
                replace_required(path, "old", "new")

    def test_compatibility_module_parses(self):
        ast.parse((ROOT / "ci/native-decoders/compat.py").read_text())

    def test_asio_include_preserves_feature_macros(self):
        source = ("// Stratux serial flow control\n"
                  "#ifndef _DEFAULT_SOURCE\n#define _DEFAULT_SOURCE 1\n#endif\n"
                  '#include "stratux_serial.h"\n')
        result = insert_asio_include(source)
        self.assertEqual(result, source.replace(
            '#include "stratux_serial.h"',
            '#include <boost/asio.hpp>\n#include "stratux_serial.h"'))
        header = "#ifndef SAMPLE_H\n#define SAMPLE_H\n#include <memory>\n#endif\n"
        self.assertEqual(insert_asio_include(header),
                         header.replace("#include <memory>",
                                        "#include <boost/asio.hpp>\n#include <memory>"))


    def test_dump1090_gcc_adaptation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "interactive.c").write_text('char spinner[4] = "|/-\\\\ ";')
            (root / "net_io.c").write_text("service = calloc(sizeof(*service), 1);")
            charset = r''' = "@ABCDEFGHIJKLMNOPQRSTUVWXYZ[\\]^_ !\"#$%&'()*+,-./0123456789:;<=>?";'''
            (root / "ais_charset.c").write_text("char ais_charset[64]" + charset)
            (root / "ais_charset.h").write_text("extern char ais_charset[64];")
            (root / "adaptive.c").write_text("radix = calloc(sizeof(unsigned), 65536);")
            port_dump1090(root)
            self.assertEqual((root / "ais_charset.c").read_text(), "char ais_charset[65]" + charset)
            self.assertEqual((root / "ais_charset.h").read_text(), "extern char ais_charset[65];")
            self.assertEqual((root / "adaptive.c").read_text(), "radix = calloc(65536, sizeof(unsigned));")
            self.assertIn("char spinner[5]", (root / "interactive.c").read_text())
            self.assertEqual((root / "net_io.c").read_text(),
                             "service = calloc(1, sizeof(*service));")

    def test_digiham_socket_adaptation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "src/mbe_synthesizer/mbe_synthesizer.cpp"
            path.parent.mkdir(parents=True)
            path.write_text(
                '    const char* socket_path = "/tmp/codecserver.sock";\n'
                '    strncpy(addr.sun_path, socket_path, strlen(socket_path));\n'
                '        throw ConnectionError("connection failure: " + std::string(strerror(errno)));\n'
                '    const char* service = ss.str().c_str();\n'
                'getaddrinfo(host.c_str(), service, &hints, &result)\n')
            port_digiham(root)
            result = path.read_text()
            self.assertNotIn("/tmp/codecserver.sock", result)
            self.assertIn("path.size() >= sizeof(addr.sun_path)", result)
            self.assertIn("std::memcpy(addr.sun_path, path.c_str(), path.size() + 1)", result)
            self.assertIn("::close(sock)", result)
            self.assertIn("const std::string service = ss.str();", result)
            self.assertIn("getaddrinfo(host.c_str(), service.c_str()", result)
