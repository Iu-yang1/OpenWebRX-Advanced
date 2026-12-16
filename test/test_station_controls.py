import unittest
from unittest.mock import patch
from owrx import station_controls as controls
from owrx.control_relay import ControlRelay


class StationControlsTest(unittest.TestCase):
    def test_backend_configuration_and_secret_isolation(self):
        c={"station_control_enabled":True,"station_control_token":"private-controller-token",
           "station_control_mappings":'{"F13":"tune_up","serial:UP":"tune_up"}',
           "station_control_hid":False,"station_control_serial":True,"station_control_baud":115200,
           "station_observation_browser":True,"station_observation_token":"private-observation-token",
           "station_control_local_devices":"[]","station_control_target":""}
        with patch.object(controls,"config",return_value=c),patch.dict("os.environ",{},clear=True):
            public=controls.browser_config()
            self.assertTrue(public["remote"])
            self.assertEqual(public["mappings"]["F13"],"tune_up")
            self.assertNotIn("private-controller-token",str(public))
            ticket=controls.issue_browser_ticket()
            self.assertTrue(controls.browser_ticket_valid(ticket))
            self.assertFalse(controls.browser_ticket_valid("private-observation-token"))
            c["station_observation_browser"]=False
            self.assertFalse(controls.browser_ticket_valid(ticket))
            self.assertIsNone(controls.issue_browser_ticket())
            controls.revoke_browser_ticket(ticket)
            c["station_observation_browser"]=True
            self.assertFalse(controls.browser_ticket_valid(ticket))
            for invalid in ('[]','{"F13":"unknown"}','{"F13":null}'):
                with self.assertRaises(ValueError):
                    controls.parse_mappings(invalid)

    def test_existing_receiver_transport(self):
        class Connection:
            def __init__(self):
                self.messages=[]
            def send(self,value):
                self.messages.append(value)
                return True
        connection,caller=Connection(),Connection()
        endpoint=controls.ReceiverEndpoint(connection)
        relay=ControlRelay()
        session=relay.register(endpoint,list(controls.ACTIONS))
        command=relay.invoke(caller,session,"tune_up","request")
        self.assertEqual(connection.messages[-1]["type"],"station_control")
        self.assertEqual(connection.messages[-1]["value"]["action"],"tune_up")
        relay.acknowledge(session,command,True)
        self.assertTrue(caller.messages[-1]["invoked"])
        relay.disconnect(endpoint)
        self.assertEqual(relay.list(),[])
