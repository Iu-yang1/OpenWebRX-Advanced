import unittest
from owrx.control_relay import ControlRelay


class Endpoint:
    def __init__(self):
        self.messages = []
    def send(self, value):
        self.messages.append(value)
        return True


class ControlRelayTest(unittest.TestCase):
    def test_correlation_and_role_isolation(self):
        relay = ControlRelay()
        a, b, caller = Endpoint(), Endpoint(), Endpoint()
        sa = relay.register(a, ["tune_up", "mute"])
        sb = relay.register(b, ["mute"])
        self.assertEqual(len(relay.list()), 2)
        with self.assertRaises(ValueError):
            relay.invoke(caller, sb, "tune_up", "1")
        command = relay.invoke(caller, sa, "tune_up", "2")
        self.assertEqual(a.messages[-1]["command"], command)
        self.assertFalse(b.messages)
        self.assertFalse(caller.messages)
        with self.assertRaises(ValueError):
            relay.acknowledge(sb, command, True)
        relay.acknowledge(sa, command, True)
        self.assertEqual(caller.messages[-1]["request_id"], "2")
        self.assertTrue(caller.messages[-1]["invoked"])
        with self.assertRaises(ValueError):
            relay.acknowledge(sa, command, True)
        relay.invoke(caller, sa, "mute", "3")
        relay.disconnect(a)
        self.assertFalse(caller.messages[-1]["invoked"])
        self.assertEqual(caller.messages[-1]["request_id"], "3")
        self.assertEqual(relay.list()[0]["session"], sb)
        with self.assertRaises(ValueError):
            relay.invoke(caller, sa, "mute", "4")
