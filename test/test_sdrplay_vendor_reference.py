import hashlib
import importlib.util
import io
import json
from pathlib import Path
import struct
import tempfile
import unittest
import wave


def load(name):
    path = Path(__file__).resolve().parents[1]/"ci"/"station-acceptance"/(name+".py")
    spec = importlib.util.spec_from_file_location(name,path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


uno = load("sdruno_reference_probe")
connect = load("sdrconnect_reference_probe")


class VendorReferenceTests(unittest.TestCase):
    def test_wav_metadata_and_realized_power(self):
        with tempfile.TemporaryDirectory() as directory:
            manifest = uno.generate(directory,12000,1,(7100000,))
            self.assertEqual(len(manifest["cases"]),9)
            for case in manifest["cases"]:
                raw = (Path(directory)/case["file"]).read_bytes()
                self.assertEqual(hashlib.sha256(raw).hexdigest(),case["sha256"])
                at = raw.index(b"auxi")+8
                self.assertEqual(struct.unpack_from("<I",raw,at+32)[0],case["center_hz"])
                self.assertEqual(struct.unpack_from("<I",raw,at+60)[0],case["gain_db"]*1000)
                with wave.open(io.BytesIO(raw),"rb") as wav:
                    self.assertEqual((wav.getnchannels(),wav.getsampwidth(),wav.getframerate(),wav.getnframes()),(2,2,12000,12000))
                    samples = struct.unpack("<24000h",wav.readframes(12000))
                import math
                self.assertAlmostEqual(10*math.log10(sum(x*x for x in samples)/12000/32768**2),case["actual_dbfs"],places=8)

    def test_cat_format(self):
        self.assertEqual(uno.parse_sm2(b"SM00668;"),-66.8)
        for bad in (b"SM00668",b"SM1;",b"SM00084;noise"):
            with self.assertRaises(ValueError):
                uno.parse_sm2(bad)

    def test_gain_law_and_no_promotion(self):
        with tempfile.TemporaryDirectory() as directory:
            manifest=uno.generate(directory,12000,1,(7100000,))
        def rows(gain_sensitive):
            result=[]
            for c in manifest["cases"]:
                power=c["actual_dbfs"]+3-(c["gain_db"] if gain_sensitive else 0)
                result.append(dict(id=c["id"],fixture_sha256=c["sha256"],vfo_hz=c["center_hz"],readings_dbm=[power]*3))
            return result
        report=uno.evaluate(manifest,rows(True))
        self.assertTrue(report["consistent"])
        self.assertAlmostEqual(report["bands"][0]["candidate_intercept_db"],3)
        self.assertFalse(report["eligible_for_live_rf_reference"])
        self.assertFalse(uno.evaluate(manifest,rows(False))["consistent"])
        self.assertFalse(uno.evaluate(manifest,rows(True)[:-1])["consistent"])

    def test_sdrconnect_read_only_and_device_correlation(self):
        class Socket:
            def send(self, raw):
                self.request=json.loads(raw)
                self.assertion=self.request["event_type"]=="get_property"
                p=self.request["property"]
                value={"started":"true","overload":"false","signal_power":"-84.5","signal_snr":"12"}.get(p,"example")
                self.messages=[json.dumps(dict(event_type="property_changed",property=p,value="stale",device="secondary")),
                               json.dumps(dict(event_type="get_property_response",property=p,value=value,device=self.request["device"]))]
            def recv(self,timeout):
                return self.messages.pop(0)
        socket=Socket()
        report=connect.snapshot(socket,"primary")
        self.assertTrue(socket.assertion)
        self.assertTrue(report["stable_control_snapshot"])
        self.assertEqual(report["signal_power_reported_db"],-84.5)
        self.assertFalse(report["eligible_for_live_rf_reference"])
