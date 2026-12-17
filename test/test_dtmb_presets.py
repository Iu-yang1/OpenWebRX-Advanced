import unittest
from owrx.config.defaults import defaultConfig
from owrx.config.dynamic import DynamicConfig
from owrx.property import PropertyLayer


class TvPresets(unittest.TestCase):
    def test_defaults(self):
        self.assertTrue(defaultConfig['station_observation_browser'])
        profiles = defaultConfig['sdrs']['sdrplay']['profiles']
        channels = [*range(474, 859, 8), *range(171, 220, 8), *range(473, 696, 6)]
        self.assertEqual(sum(k.startswith('dtmb-') for k in profiles.keys()), 94)
        for mhz in channels:
            p = profiles[f'dtmb-{mhz}']
            self.assertEqual((p['center_freq'], p['start_freq'], p['start_mod'], p['samp_rate']),
                             (mhz * 1000000, mhz * 1000000, 'dtmb', 10000000))

    def test_upgrade_preserves_user_settings(self):
        profiles = PropertyLayer(**{'dtmb-474': 'custom', '23cm': 'old'})
        config = PropertyLayer(station_observation_browser=False, sdrs=PropertyLayer(
            rsp=PropertyLayer(type='sdrplay', profiles=profiles),
            rtl=PropertyLayer(type='rtlsdr', profiles=PropertyLayer())))
        DynamicConfig.add_dtmb_profiles(config)
        self.assertEqual(profiles['dtmb-474'], 'custom')
        self.assertEqual(profiles['23cm'], 'old')
        self.assertFalse(config['station_observation_browser'])
        self.assertFalse(list(config['sdrs']['rtl']['profiles'].keys()))
        del profiles['dtmb-482']
        DynamicConfig.add_dtmb_profiles(config)
        self.assertNotIn('dtmb-482', profiles)

    def test_upgrade_from_test2(self):
        profiles = PropertyLayer(**{'dtmb-474': 'custom'})
        device = PropertyLayer(type='sdrplay', profiles=profiles, dtmb_presets_added=True)
        config = PropertyLayer(sdrs=PropertyLayer(rsp=device))
        DynamicConfig.add_dtmb_profiles(config)
        self.assertNotIn('dtmb-482', profiles)
        self.assertEqual(profiles['dtmb-474'], 'custom')
        self.assertIn('dtmb-695', profiles)
        self.assertIn('dtmb-858', profiles)
        self.assertIn('dtmb-171', profiles)
