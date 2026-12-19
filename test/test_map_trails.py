import threading
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

from owrx.map import Map, LatLngLocation


@patch("owrx.map.Config.get", return_value=dict(map_position_retention_time=600,
       map_ignore_indirect_reports=False, map_prefer_recent_reports=True))
class MapTrailTest(unittest.TestCase):
    def setUp(self):
        self.m = Map.__new__(Map)
        self.m.positionsLock = threading.Lock()
        self.m.positions, self.m.calls = {}, []
        self.live = Mock()
        self.m.clients = [self.live]
        self.start = datetime.now(timezone.utc) - timedelta(seconds=200)

    def report(self, mode, t, lon, key="A"):
        self.m.updateLocation(key, LatLngLocation(29, lon), mode,
                              timestamp=self.start + timedelta(seconds=t))

    def snapshot(self):
        client = Mock()
        self.m.addClient(client)
        self.m.removeClient(client)
        return client.write_update.call_args.args[0][0]

    def test_history_and_live(self, config):
        for mode in ("APRS", "AIS", "ADSB"):
            self.report(mode, 1, 110)
            self.report(mode, 2, 111)
            self.report(mode, 3, 111)
            self.report(mode, 2, 112)
            self.assertNotIn("trail", self.live.write_update.call_args.args[0][0])
            self.assertEqual([p[2] for p in self.snapshot()["trail"]], [110, 111])
            self.m.removeLocation("A")

    def test_limits_and_mode_change(self, config):
        for t in range(150):
            self.report("ADSB", t, t)
        self.assertEqual(len(self.snapshot()["trail"]), 128)
        config.return_value["map_position_retention_time"] = 60
        self.report("ADSB", 199, 150)
        self.assertEqual(self.snapshot()["trail"][0][2], 139)
        self.report("AIS", 200, 151)
        self.assertEqual(len(self.snapshot()["trail"]), 1)
        self.report("Stations", 200, 152)
        self.assertNotIn("trail", self.snapshot())
