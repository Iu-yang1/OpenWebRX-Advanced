import unittest
from owrx.receiver_tap import TapHub, TapAdapter
from owrx.signal_stream import SignalDescriptor
from threading import Event


class ReceiverTapTest(unittest.TestCase):
    def test_exact_and_backpressure(self):
        hub = TapHub()
        desc = SignalDescriptor("af","ri16_le",12000,14074000,"fixture")
        adapter = TapAdapter(hub,desc)
        self.assertEqual(adapter.open(Event()),desc)
        hub.publish(b"\x01\x02"*8)
        self.assertEqual(adapter.read(),b"\x01\x02"*8)
        for _ in range(33):
            hub.publish(b"\x03\x04")
        with self.assertRaisesRegex(RuntimeError,"backpressure"):
            adapter.read()
        self.assertIsNone(hub.adapter)
        fresh = TapAdapter(hub,desc)
        fresh.open(Event())
        hub.invalidate()
        with self.assertRaisesRegex(RuntimeError,"configuration_changed"):
            fresh.read()

    def test_generation_invalidates_before_open(self):
        hub = TapHub()
        desc = SignalDescriptor("if","cf32_le",12000,14074000,"fixture")
        adapter = TapAdapter(hub,desc)
        hub.invalidate()
        with self.assertRaisesRegex(ValueError,"configuration changed"):
            adapter.open(Event())
