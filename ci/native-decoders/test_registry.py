import ast
import json
from pathlib import Path
import re
import unittest
import tempfile
from compat import insert_asio_include, replace_required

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
        specs = LOCK["core"] + [s for g in LOCK["groups"].values() for s in g]
        self.assertEqual(len({s[0] for s in specs}), len(specs))
        for name, repo, sha in specs:
            self.assertRegex(repo, r"^[\w.-]+/[\w.-]+$")
            self.assertRegex(sha, r"^[0-9a-f]{40}$")
        self.assertTrue(set(LOCK["needsCore"]) <= set(LOCK["groups"]))
        self.assertEqual(LOCK["target"]["csdr"], "0.18.45")
        self.assertEqual(LOCK["target"]["python"], "3.14")

    def test_builder_parses(self):
        ast.parse((ROOT / "ci/native-decoders/build.py").read_text())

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
