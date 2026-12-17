"""Authenticated remote control of an explicitly registered receiver page."""
import hmac
import json
from owrx.station_controls import service_token
from owrx.controllers import Controller
from owrx.control_relay import ControlRelay
from owrx.websocket import Handler, WebSocketConnection

RELAY = ControlRelay()


class ControlSocket(Handler):
    def __init__(self):
        self.connection = None
        self.role = None
        self.session = None

    def handleTextMessage(self, connection, message):
        self.connection = connection
        try:
            value = json.loads(message)
            if not isinstance(value, dict):
                raise ValueError("Expected JSON object")
            kind = value.get("type")
            if self.role is None:
                expected = service_token("station_control_token","OWRX_CONTROL_TOKEN")
                token = value.get("token")
                if not expected or not isinstance(token, str) or not hmac.compare_digest(expected.encode(), token.encode()):
                    raise ValueError("Control token required")
                if kind == "register":
                    self.session = RELAY.register(connection, value["actions"])
                    self.role = "receiver"
                    connection.send({"type": "registered", "session": self.session})
                elif kind == "authenticate":
                    self.role = "controller"
                    connection.send({"type": "authenticated"})
                else:
                    raise ValueError("Register receiver or authenticate controller first")
            elif self.role == "controller" and kind == "list":
                connection.send({"type": "sessions", "sessions": RELAY.list()})
            elif self.role == "controller" and kind == "invoke":
                RELAY.invoke(connection, value["session"], value["action"], value["request_id"])
            elif self.role == "receiver" and kind == "result":
                if type(value["invoked"]) is not bool:
                    raise ValueError("invoked must be boolean")
                RELAY.acknowledge(self.session, value["command"], value["invoked"], value.get("error"))
            else:
                raise ValueError("Invalid command for connection role")
        except (ValueError, KeyError, TypeError, OSError) as exc:
            connection.send({"type": "error", "error": str(exc),
                             "request_id": value.get("request_id") if isinstance(locals().get("value"), dict) else None})

    def handleBinaryMessage(self, connection, data):
        connection.send({"type": "error", "error": "Commands must be JSON"})

    def handleClose(self):
        if self.connection is not None:
            RELAY.disconnect(self.connection)


class ControlWebSocketController(Controller):
    def indexAction(self):
        connection = WebSocketConnection(self.handler, ControlSocket())
        connection.handle()
