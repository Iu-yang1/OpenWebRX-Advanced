"""Authenticated independent receive streams and server recording API."""
import hmac
import json
import os
from pathlib import Path
import shutil
from owrx.controllers import Controller, BodySizeError
from owrx.config.core import CoreConfig
from owrx.observation import CaptureRequest, ObservationManager
from owrx.signal_stream import AF_MODES
from owrx.observation_native import NativeObservation
from owrx.sdr import SdrService
from owrx.websocket import Handler, WebSocketConnection
from owrx.station_controls import service_token, browser_ticket_valid

# Configure in the service environment. Separate from the public RX and RF magic key.
MANAGER = ObservationManager(int(os.environ.get("OWRX_OBSERVATION_MAX_JOBS", "2")))
MAX_BYTES = int(os.environ.get("OWRX_OBSERVATION_MAX_BYTES", "1073741824"))
RESERVE_BYTES = int(os.environ.get("OWRX_OBSERVATION_RESERVE_BYTES", "536870912"))


def authorized(token):
    if browser_ticket_valid(token):
        return True
    expected = service_token("station_observation_token","OWRX_OBSERVATION_TOKEN")
    return bool(expected) and isinstance(token, str) and hmac.compare_digest(expected.encode(), token.encode())


def root():
    return Path(CoreConfig().get_data_directory()) / "observations"


def new_job(value, background=False, send=None):
    request = CaptureRequest.parse(value, MAX_BYTES)
    if value.get("receiver_tap") is not None:
        from owrx.receiver_tap import resolve
        if background:
            raise ValueError("Current receiver tap is a foreground stream")
        adapter = resolve(value["receiver_tap"]).makeTap(request.kind)
        if adapter.descriptor.source_id != request.source_id:
            raise ValueError("Receiver source changed")
        return MANAGER.start(request, adapter, send=send)
    source = SdrService.getSource(request.source_id)
    if source is None:
        raise ValueError("Unknown or unavailable SDR source")
    return MANAGER.start(request, NativeObservation(source, request), root() if background else None,
                         send=send, reserve_bytes=RESERVE_BYTES)


def recordings():
    directory = root()
    if not directory.is_dir():
        return []
    return [{"name": p.name, "bytes": p.stat().st_size} for p in sorted(directory.iterdir())
            if p.is_file() and p.suffix in (".sigmf-data", ".sigmf-meta", ".ts", ".wav")]


class ObservationController(Controller):
    def reply(self, data, code=200):
        self.send_response(json.dumps(data, allow_nan=False), code=code, content_type="application/json",
                           headers={"Cache-Control": "no-store"})

    def handle_request(self):
        auth = self.request.headers.get("Authorization", "")
        if not auth.startswith("Bearer ") or not authorized(auth[7:]):
            self.reply({"error": "Observation token required"}, 403)
            return
        try:
            super().handle_request()
        except (ValueError, TypeError, KeyError, BodySizeError, OSError) as exc:
            self.reply({"error": str(exc)}, 400)

    def indexAction(self):
        sources = SdrService.getActiveSources()
        result = []
        for key in sources.keys():
            source = sources[key]
            props = source.getProps()
            result.append({"id": key, "name": source.getName(), "center_freq": props["center_freq"],
                           "sample_rate": props["samp_rate"]})
        self.reply({"protocol": 1, "kinds": ["iq", "if", "af"], "af_modes": list(AF_MODES),
                    "max_bytes": MAX_BYTES, "max_jobs": MANAGER.maximum_jobs, "sources": result,
                    "jobs": MANAGER.list(), "recordings": recordings()})

    def startAction(self):
        body = self.get_body(max_size=65536)
        value = json.loads(body or b"{}")
        if not isinstance(value, dict):
            raise ValueError("Expected a JSON object")
        self.reply(new_job(value, background=True).status(), 201)

    def stopAction(self):
        self.reply(MANAGER.stop(self.request.matches.group(1)))

    def fileAction(self):
        filename = self.request.matches.group(1)
        path = root() / filename
        if not path.is_file():
            self.reply({"error": "Recording not found"}, 404)
            return
        with path.open("rb") as stream:
            self.handler.send_response(200)
            self.handler.send_header("Content-Type", "application/octet-stream")
            self.handler.send_header("Content-Disposition", 'attachment; filename="' + filename + '"')
            self.handler.send_header("Content-Length", str(path.stat().st_size))
            self.handler.send_header("Cache-Control", "no-store")
            self.handler.end_headers()
            try:
                shutil.copyfileobj(stream, self.handler.wfile, length=65536)
            except (BrokenPipeError, ConnectionResetError):
                return

    def deleteAction(self):
        identifier = self.request.matches.group(1)
        if any(j["id"] == identifier and j["state"] in ("starting", "running") for j in MANAGER.list()):
            raise ValueError("Stop the active recording first")
        for suffix in (".wav", ".sigmf-data", ".sigmf-meta", ".ts"):
            (root() / (identifier + suffix)).unlink(missing_ok=True)
        self.reply({"deleted": identifier})


class ObservationSocket(Handler):
    def __init__(self):
        self.job = None

    def handleTextMessage(self, connection, message):
        try:
            value = json.loads(message)
            if not isinstance(value, dict):
                raise ValueError("Expected JSON object")
            if value.get("type") == "start":
                if self.job is not None and self.job.thread.is_alive():
                    raise ValueError("Stop the existing observation first")
                if not authorized(value.get("token")):
                    raise ValueError("Observation token required")

                def send(data):
                    if not connection.send(data):
                        raise ConnectionError("Observation websocket disconnected")

                self.job = new_job(value["request"], send=send)
            elif value.get("type") == "stop" and self.job:
                self.job.stop()
            elif value.get("type") == "status" and self.job:
                connection.send({"type": "status", **self.job.status()})
            else:
                raise ValueError("Unknown observation command")
        except (ValueError, KeyError, TypeError, OSError) as exc:
            connection.send({"type": "error", "error": str(exc)})

    def handleBinaryMessage(self, connection, data):
        connection.send({"type": "error", "error": "Commands must be JSON"})

    def handleClose(self):
        if self.job and self.job.thread.is_alive():
            self.job.stop("disconnect")


class ObservationWebSocketController(Controller):
    def indexAction(self):
        connection = WebSocketConnection(self.handler, ObservationSocket())
        connection.handle()
