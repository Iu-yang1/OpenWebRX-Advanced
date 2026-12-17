"""Packet-aligned transport stream adapter for observation jobs."""
from queue import Empty
from time import monotonic


class TransportRecording:
    kind = "ts"
    frame_bytes = 188

    def __init__(self, subscription, frequency, duration):
        self.subscription = subscription
        self.frequency = frequency
        self.duration = duration
        self.mux = None
        self.pending = bytearray()

    def as_dict(self):
        return {"kind": self.kind, "frequency": self.frequency, "mode": "dtmb",
                "datatype": "mpegts", "packet_bytes": self.frame_bytes}

    def open(self, halt):
        self.halt = halt
        self.mux, self.stream = self.subscription.__enter__()
        self.start = None
        return self

    def read(self):
        deadline = monotonic() + 15
        while not self.halt.is_set():
            if self.start and self.duration and monotonic() - self.start >= self.duration:
                return None
            if self.mux.stop.is_set() or self.stream not in self.mux.clients:
                raise RuntimeError("DTMB source stopped or recorder overrun")
            try:
                self.pending.extend(self.stream.get(timeout=0.25))
            except Empty:
                if monotonic() >= deadline:
                    raise TimeoutError("DTMB transport stream timeout")
                continue
            size = len(self.pending) // 188 * 188
            if size:
                if self.start is None:
                    self.start = monotonic()
                data = bytes(self.pending[:size])
                del self.pending[:size]
                return data

    def cancel(self):
        # CaptureJob signals its halt event before calling this hook.
        pass

    def close(self):
        if self.mux is not None:
            self.subscription.__exit__(None, None, None)
            self.mux = None
