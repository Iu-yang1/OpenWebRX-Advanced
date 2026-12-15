import io
import socket
import threading
import time
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from owrx.websocket import WebSocketConnection, WebSocketException


class WebSocketLifecycleTest(TestCase):
    def setUp(self):
        self.listener = socket.socket()
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(1)
        self.peer = socket.create_connection(self.listener.getsockname(), timeout=2)
        self.accepted, _ = self.listener.accept()
        for sock in (self.listener, self.peer, self.accepted):
            self.addCleanup(sock.close)
        self.handler = SimpleNamespace(connection=self.accepted, wfile=io.BytesIO(),
            headers={"Upgrade": "websocket", "Sec-WebSocket-Key": "dGhlIHNhbXBsZSBub25jZQ=="})
    
    def test_invalid_upgrade_does_not_allocate_pipe(self):
        self.handler.headers = {}
        with patch("owrx.websocket.Pipe") as pipe:
            with self.assertRaises(WebSocketException):
                WebSocketConnection(self.handler, Mock())
            pipe.assert_not_called()

    def test_handler_exception_does_not_leak_resources(self):
        handler = Mock()
        handler.handleClose.side_effect = RuntimeError("close callback failed")
        conn = WebSocketConnection(self.handler, handler)
        recv, send = conn.interruptPipeRecv, conn.interruptPipeSend
        with patch.object(conn, "read_loop"), self.assertLogs("owrx.websocket", level="ERROR"):
            conn.handle()
        self.assertFalse(conn.open)
        self.assertTrue(recv.closed)
        self.assertTrue(send.closed)
        self.assertIsNone(conn.pingTimer)
        self.assertNotIn(conn, WebSocketConnection.connections)
        conn.close()

    def test_early_close_is_not_reopened(self):
        conn = WebSocketConnection(self.handler, Mock())
        conn.close()
        conn.handle()
        self.assertFalse(conn.open)
        self.assertIsNone(conn.interruptPipeRecv)

    def test_close_all_uses_snapshot(self):
        first, second = Mock(), Mock()
        with patch.object(WebSocketConnection, "connections", [first, second]):
            first.close.side_effect = lambda: WebSocketConnection.connections.remove(first)
            WebSocketConnection.closeAll()
            second.close.assert_called_once()

    def test_ping_payload_and_split_tcp_frames(self):
        self.handler.rfile = self.accepted.makefile("rb")
        self.addCleanup(self.handler.rfile.close)
        handler = Mock()
        conn = WebSocketConnection(self.handler, handler)
        thread = threading.Thread(target=conn.handle)
        thread.start()
        try:
            def masked(opcode, data):
                key = b"abcd"
                return bytes([0x80 | opcode, 0x80 | len(data)]) + key + bytes(
                    byte ^ key[i % 4] for i, byte in enumerate(data))
            frame = masked(1, b"split message") + masked(9, b"ping-payload")
            for chunk in (frame[:1], frame[1:5], frame[5:11], frame[11:]):
                self.peer.sendall(chunk)
                time.sleep(0.02)
            expected = b"\x8a\x0cping-payload"
            data = bytearray()
            while len(data) < len(expected):
                data.extend(self.peer.recv(len(expected)-len(data)))
            self.assertEqual(bytes(data), expected)
            handler.handleTextMessage.assert_called_once_with(conn, "split message")
        finally:
            conn.close()
            thread.join(3)
        self.assertFalse(thread.is_alive())
