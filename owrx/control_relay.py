"""Explicitly opted-in browser receiver action relay; no hardware privileges."""
from threading import Lock
from time import monotonic
from uuid import uuid4


class ControlRelay:
    def __init__(self):
        self.lock = Lock()
        self.sessions = {}
        self.pending = {}

    def register(self, endpoint, actions):
        if not isinstance(actions, list) or not actions or len(actions) > 128 or any(
                not isinstance(a, str) or not a or len(a) > 64 for a in actions):
            raise ValueError("Invalid action registry")
        identifier = uuid4().hex
        with self.lock:
            self.sessions[identifier] = (endpoint, tuple(dict.fromkeys(actions)))
        return identifier

    def list(self):
        with self.lock:
            return [{"session": k, "actions": list(v[1])} for k, v in self.sessions.items()]

    def invoke(self, caller, session, action, request_id):
        if not isinstance(request_id, str) or not request_id or len(request_id) > 128:
            raise ValueError("A request_id string is required")
        with self.lock:
            now = monotonic()
            self.pending = {k: v for k, v in self.pending.items() if v[3] > now}
            if session not in self.sessions:
                raise ValueError("Receiver session disconnected or unknown")
            target, actions = self.sessions[session]
            if action not in actions:
                raise ValueError("Unknown action for receiver session")
            if sum(v[0] == session for v in self.pending.values()) >= 64:
                raise ValueError("Receiver action queue full")
            command = uuid4().hex
            self.pending[command] = (session, caller, request_id, now + 30)
        if not target.send({"type": "invoke", "command": command, "action": action}):
            with self.lock:
                self.pending.pop(command, None)
            raise ValueError("Receiver session disconnected")
        return command

    def acknowledge(self, session, command, applied, error=None):
        with self.lock:
            pending = self.pending.get(command)
            if not pending or pending[0] != session:
                raise ValueError("Unknown command for receiver session")
            del self.pending[command]
        _, caller, request_id, expiry = pending
        if monotonic() <= expiry:
            caller.send({"type": "result", "request_id": request_id, "command": command,
                         "invoked": bool(applied), "error": str(error)[:256] if error else None})

    def disconnect(self, endpoint):
        with self.lock:
            sessions = {k for k, v in self.sessions.items() if v[0] is endpoint}
            for key in sessions:
                del self.sessions[key]
            pending = [(k,v) for k,v in self.pending.items() if v[0] in sessions or v[1] is endpoint]
            for key, _ in pending:
                del self.pending[key]
        for command, (session, caller, request_id, _) in pending:
            if session in sessions and caller is not endpoint:
                caller.send({"type": "result", "request_id": request_id, "command": command,
                             "invoked": False, "error": "Receiver disconnected before acknowledgement"})
