"""Real loopback TCP WebSocket/recording soak with a simulated sample source."""
import io
import json
import os
import socket
import struct
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from owrx.websocket import WebSocketConnection
from owrx.controllers.observation import ObservationSocket
from owrx.controllers.control_relay import ControlSocket
from owrx.observation import ObservationManager, CaptureRequest
from owrx.receiver_tap import TapHub, TapAdapter, register, unregister
from owrx.signal_stream import SignalDescriptor, unpack_frame


class Peer:
    def __init__(self, handler):
        with socket.socket() as listener:
            listener.bind(("127.0.0.1",0))
            listener.listen(1)
            self.socket = socket.create_connection(listener.getsockname(),timeout=10)
            self.accepted,_ = listener.accept()
        self.reader = self.socket.makefile("rb")
        self.server_reader = self.accepted.makefile("rb")
        http = SimpleNamespace(connection=self.accepted,rfile=self.server_reader,wfile=io.BytesIO(),
            headers={"Upgrade":"websocket","Sec-WebSocket-Key":"dGhlIHNhbXBsZSBub25jZQ=="})
        self.connection = WebSocketConnection(http,handler)
        self.thread = threading.Thread(target=self.connection.handle,daemon=True)
        self.thread.start()

    def send(self, value):
        data = json.dumps(value).encode()
        size = len(data)
        key = b"abcd"
        header = bytes([0x81,0x80|size]) if size < 126 else b"\x81\xfe"+struct.pack("!H",size)
        self.socket.sendall(header+key+bytes(b^key[i%4] for i,b in enumerate(data)))

    def receive(self):
        while True:
            head = self.reader.read(2)
            if len(head) != 2:
                raise EOFError("WebSocket ended")
            opcode,size = head[0]&15,head[1]&127
            if size in (126,127):
                size = int.from_bytes(self.reader.read(2 if size==126 else 8),"big")
            data = self.reader.read(size)
            if len(data)!=size:
                raise EOFError("Truncated frame")
            if opcode == 1:
                return json.loads(data)
            if opcode == 2:
                return data
            if opcode == 8:
                raise EOFError("Peer closed")
            if opcode == 9:
                mask = b"abcd"
                self.socket.sendall(bytes([0x8a,0x80|len(data)])+mask+bytes(b^mask[i%4] for i,b in enumerate(data)))

    def close(self):
        self.connection.close()
        self.thread.join(5)
        self.reader.close()
        self.server_reader.close()
        self.socket.close()
        self.accepted.close()
        if self.thread.is_alive():
            raise RuntimeError("WebSocket thread did not close")


class PacedAdapter:
    def __init__(self, descriptor, block, interval):
        self.descriptor,self.block,self.interval = descriptor,block,interval
        self.stop = threading.Event()
        self.next = None

    def open(self, halt):
        self.next = time.monotonic()
        return self.descriptor

    def read(self):
        self.next += self.interval
        if self.stop.wait(max(0,self.next-time.monotonic())):
            return None
        return self.block

    def cancel(self):
        self.stop.set()

    def close(self):
        self.cancel()


class TransportTest(unittest.TestCase):
    def peer(self, handler):
        peer = Peer(handler)
        self.addCleanup(peer.close)
        return peer

    def test_control_and_observation_tcp_soak(self):
        seconds = int(os.environ.get("OWRX_OBSERVATION_SOAK_SECONDS","3"))
        rate = 192000
        frames_per_block = rate//50
        block = struct.pack("<ff",.125,-.25)*frames_per_block
        descriptor = SignalDescriptor("if","cf32_le",rate,14074000,"fixture","sam")
        hub = TapHub()
        class Receiver:
            def makeTap(self, kind):
                if kind != "if":
                    raise ValueError("Unexpected stage")
                return TapAdapter(hub,descriptor)
        receiver = Receiver()
        capability = register(receiver)
        self.addCleanup(unregister,capability)
        manager = ObservationManager(2)
        token = "integration-fixture"
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ,{"OWRX_OBSERVATION_TOKEN":token,"OWRX_CONTROL_TOKEN":token}), patch("owrx.controllers.observation.MANAGER",manager):
            # Production control sockets carry request/response frames on TCP.
            target = self.peer(ControlSocket())
            caller = self.peer(ControlSocket())
            target.send({"type":"register","token":token,"actions":["tune_up","observation"]})
            session = target.receive()["session"]
            caller.send({"type":"authenticate","token":token})
            self.assertEqual(caller.receive()["type"],"authenticated")
            caller.send({"type":"list"})
            self.assertEqual(caller.receive()["sessions"][0]["session"],session)
            obs = self.peer(ObservationSocket())
            request = {"source_id":"fixture","kind":"if","sample_rate":48000,"frequency":14074000,
                       "duration":seconds,"max_bytes":rate*seconds*8,"receiver_tap":capability}
            obs.send({"type":"start","token":token,"request":request})
            self.assertEqual(obs.receive()["descriptor"],descriptor.as_dict())
            audio = SignalDescriptor("af","ri16_le",48000,14074000,"fixture","sam")
            pcm = struct.pack("<h",1234)*960
            recording = CaptureRequest.parse({"source_id":"fixture","kind":"af","mode":"sam",
                "sample_rate":48000,"duration":seconds,"max_bytes":96000*seconds},96000*seconds)
            job = manager.start(recording,PacedAdapter(audio,pcm,.02),directory=directory)
            producer = PacedAdapter(descriptor,block,.02)
            producer.open(threading.Event())
            done = threading.Event()
            def feed():
                while not done.is_set():
                    data = producer.read()
                    if data is None:
                        return
                    hub.publish(data)
            thread = threading.Thread(target=feed,daemon=True)
            thread.start()
            start = time.monotonic()
            count,seq = 0,0
            try:
                caller.send({"type":"invoke","session":session,"action":"observation","request_id":"during-capture"})
                invocation = target.receive()
                self.assertEqual(invocation["action"],"observation")
                target.send({"type":"result","command":invocation["command"],"invoked":True})
                self.assertTrue(caller.receive()["invoked"])
                while True:
                    data = obs.receive()
                    if isinstance(data,dict):
                        self.assertEqual(data["type"],"ended")
                        self.assertEqual(data["state"],"finished")
                        self.assertEqual(data["reason"],"capture_limit")
                        break
                    sequence,index,n,payload = unpack_frame(descriptor,data)
                    self.assertEqual((sequence,index),(seq,count))
                    self.assertEqual(payload,block[:n*8])
                    count += n
                    seq += 1
                self.assertEqual(count,rate*seconds)
                job.thread.join(10)
                self.assertEqual(job.status()["state"],"finished")
                self.assertEqual(job.status()["samples"],48000*seconds)
                self.assertEqual(next(Path(directory).glob("*.wav")).stat().st_size,44+96000*seconds)
                print(json.dumps({"loopback_seconds":seconds,"network_bytes":count*8,
                                  "wall_seconds":time.monotonic()-start,"wav_bytes":96000*seconds}))
            finally:
                done.set()
                producer.cancel()
                thread.join(3)
                job.stop()
                job.thread.join(5)
