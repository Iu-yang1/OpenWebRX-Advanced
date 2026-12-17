import json
import os
import pty
import threading
import unittest
from owrx.local_controls import parse_devices,SerialEvents,read_device,LocalControlManager


class LocalControlsTest(unittest.TestCase):
    def test_serial_parser_and_pty_transport(self):
        parser = SerialEvents()
        self.assertEqual(parser.feed(b"U"),[])
        self.assertEqual(parser.feed(b"P\r\nDOWN\n"),["serial:UP","serial:DOWN"])
        self.assertEqual(parser.feed(b"x"*300+b"UP\nOK\n"),["serial:OK"])
        master,slave = pty.openpty()
        stop,received = threading.Event(),threading.Event()
        values = []
        def emit(key,repeat):
            values.append((key,repeat))
            received.set()
        spec = parse_devices(json.dumps([{"type":"serial","path":os.ttyname(slave),"baud":115200}]),115200)[0]
        worker = threading.Thread(target=read_device,args=(spec,stop,emit),daemon=True)
        worker.start()
        try:
            for _ in range(30):
                os.write(master,b"UP\n")
                if received.wait(.1):
                    break
            self.assertTrue(received.is_set())
            self.assertEqual(values[0],("serial:UP",False))
        finally:
            stop.set()
            worker.join(3)
            os.close(master)
            os.close(slave)
        self.assertFalse(worker.is_alive())

    def test_routing_ambiguity_and_target(self):
        class Relay:
            def __init__(self):
                self.calls=[]
            def invoke(self,caller,session,action,request_id):
                self.calls.append((session,action))
        bridge,relay = LocalControlManager(),Relay()
        bridge.configure([],{"serial:UP":"tune_up","serial:M":"mute"},"")
        bridge.register("one","10.0.0.1",relay)
        self.assertTrue(bridge.dispatch("serial:UP"))
        bridge.register("two","10.0.0.2",relay)
        self.assertFalse(bridge.dispatch("serial:UP"))
        bridge.configure([],{"serial:UP":"tune_up","serial:M":"mute"},"10.0.0.2")
        self.assertTrue(bridge.dispatch("serial:UP"))
        self.assertFalse(bridge.dispatch("serial:M",True))
        self.assertEqual(relay.calls,[("one","tune_up"),("two","tune_up")])
        bridge.unregister("two")
        self.assertFalse(bridge.dispatch("serial:UP"))

    def test_device_config(self):
        with self.assertRaises(ValueError):
            parse_devices('[{"type":"serial","path":"/etc/passwd"}]',115200)
        hid = parse_devices('[{"type":"hid","path":"/dev/hidraw0","vendor_id":1234,"product_id":5678,"numbered_reports":false}]',115200)
        self.assertFalse(hid[0]["numbered_reports"])
