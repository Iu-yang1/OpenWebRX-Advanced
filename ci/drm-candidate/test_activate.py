import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import activate as a

class TestActivate(unittest.TestCase):
    def test_verification_binds_build_and_replay_to_same_binary(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            binary = root / "build/dream"
            binary.parent.mkdir()
            binary.write_bytes(b"local binary")
            sha = a.digest(binary)
            (root/"build-report.json").write_text(json.dumps(dict(core=a.CORE,
                adapter=a.ADAPTER,binary_sha256=sha,linked_fdk="vendored static",
                upstream_xhe_tests="passed")))
            report = dict(binary_sha256=sha, fixture_sha256=a.FIXTURE,
                real_xhe_replay=dict(xhe_services=[{"audio_coding":3}],status_errors=[],audible_seconds=5),
                pipe=dict(bytes=384000,status_messages=2))
            (root/"acceptance.json").write_text(json.dumps(report))
            self.assertEqual(a.verify(root,root),(binary,sha))
            binary.write_bytes(b"changed")
            with self.assertRaises(ValueError):
                a.verify(root,root)

    def test_rollback_restores_only_owned_dropin(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dropin = root/"91.conf"
            previous = root/"activation.json"
            other = root/"90.conf"
            other.write_bytes(b"existing service override")
            dropin.write_bytes(b"candidate")
            previous.write_text(json.dumps(dict(dropin=None)))
            with patch.object(a,"DROPIN",dropin), patch.object(a,"PREVIOUS",previous), patch.object(a,"restart") as restart:
                a.rollback()
                restart.assert_called_once()
            self.assertFalse(dropin.exists())
            self.assertEqual(other.read_bytes(),b"existing service override")
