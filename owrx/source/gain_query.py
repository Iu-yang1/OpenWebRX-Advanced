"""Correlated request/response on the private connector's local TCP socket."""
import json
import select
import time
import uuid


class GainQuery:
    def __init__(self):
        self.buffer = b""

    def read(self, sock, timeout=0.75):
        nonce = uuid.uuid4().hex.encode("ascii")
        sock.sendall(b"gain_query:"+nonce+b"\n")
        deadline = time.monotonic()+timeout
        while True:
            while b"\n" in self.buffer:
                line, self.buffer = self.buffer.split(b"\n", 1)
                token, sep, payload = line.partition(b":")
                if sep and token == nonce:
                    state = json.loads(payload)
                    if not isinstance(state, dict):
                        raise ValueError("invalid gain response")
                    return state
            remaining = deadline-time.monotonic()
            if remaining <= 0 or not select.select([sock], [], [], remaining)[0]:
                raise TimeoutError("connector gain query timed out")
            data = sock.recv(4096)
            if not data:
                raise OSError("connector closed control socket")
            self.buffer += data
            if len(self.buffer) > 65536:
                self.buffer = b""
                raise ValueError("connector gain response too large")
