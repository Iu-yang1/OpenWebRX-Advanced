"""Server-owned receiver integration settings and scoped browser access."""
import json
import os
import re
from threading import Lock
from uuid import uuid4

ACTIONS = ("tune_up","tune_down","volume_up","volume_down","squelch_up","squelch_down",
           "mute","legacy_nr","spectrum","audio_record","observation","eq_next","nr_next",
           "sync_next","afc_toggle","exact_tap")
SETTINGS_KEYS = ("station_control_enabled","station_control_token","station_control_mappings",
                 "station_control_hid","station_control_serial","station_control_baud",
                 "station_observation_token","station_observation_browser",
                 "station_control_local_devices","station_control_target")
BAUD_RATES = (9600,19200,38400,57600,115200)
_tickets = set()
_ticket_lock = Lock()


def config():
    from owrx.config import Config
    return Config.get()


def service_token(key, environment):
    # Preserve existing service environment deployments; no token is sent to a browser.
    return os.environ.get(environment) or config()[key] or ""


def parse_mappings(value):
    raw = json.loads(value or "{}")
    if not isinstance(raw,dict) or len(raw)>256:
        raise ValueError("Controller mappings must be a JSON object (up to 256 entries)")
    for key,action in raw.items():
        if not isinstance(key,str) or not re.fullmatch(r"[A-Za-z0-9_.:+-]{1,256}",key) or action not in ACTIONS:
            raise ValueError("Invalid controller mapping key or action")
    return raw


def browser_config():
    c = config()
    try:
        mappings = parse_mappings(c["station_control_mappings"])
    except (ValueError,TypeError):
        mappings = {}
    remote = bool(c["station_control_enabled"] and service_token("station_control_token","OWRX_CONTROL_TOKEN"))
    from owrx.local_controls import parse_devices, LOCAL_CONTROLS
    try:
        local = parse_devices(c["station_control_local_devices"],c["station_control_baud"]) if c["station_control_enabled"] else []
    except (ValueError,TypeError):
        local = []
    LOCAL_CONTROLS.configure(local,mappings,c["station_control_target"])
    return {"enabled":bool(c["station_control_enabled"]),
            "remote":remote,"channel":bool(remote or local),
            "mappings":mappings,"hid":bool(c["station_control_hid"]),"serial":bool(c["station_control_serial"]),
            "baud":c["station_control_baud"]}


def issue_browser_ticket():
    if not config()["station_observation_browser"]:
        return None
    ticket = uuid4().hex + uuid4().hex
    with _ticket_lock:
        _tickets.add(ticket)
    return ticket


def revoke_browser_ticket(ticket):
    with _ticket_lock:
        _tickets.discard(ticket)


def browser_ticket_valid(ticket):
    if not isinstance(ticket,str):
        return False
    with _ticket_lock:
        valid = ticket in _tickets
    return valid and bool(config()["station_observation_browser"])


class ReceiverEndpoint:
    """Wrap an existing listening WebSocket; never distribute the controller secret."""
    def __init__(self, connection):
        self.connection = connection

    def send(self,value):
        return self.connection.send({"type":"station_control","value":value})
