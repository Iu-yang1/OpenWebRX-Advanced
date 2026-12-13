import io
import socket
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from owrx.websocket import WebSocketConnection


class WebSocketTcpNoDelayTest(TestCase):
    def test_constructor_enables_nodelay_on_accepted_tcp_socket(self):
        # Use a real loopback TCP socket, not a mock of setsockopt.
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen(1)
            with socket.create_connection(listener.getsockname(), timeout=2) as peer:
                accepted, _ = listener.accept()
                with accepted:
                    accepted.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 0)
                    handler = SimpleNamespace(
                        connection=accepted,
                        headers={
                            "Upgrade": "websocket",
                            "Sec-WebSocket-Key": "dGhlIHNhbXBsZSBub25jZQ==",
                        },
                        wfile=io.BytesIO(),
                    )
                    with patch.object(WebSocketConnection, "resetPing"):
                        conn = WebSocketConnection(handler, Mock())
                    try:
                        self.assertEqual(
                            accepted.getsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY), 1
                        )
                        self.assertFalse(accepted.getblocking())
                        self.assertIn(b"101 Switching Protocols", handler.wfile.getvalue())
                        self.assertIn(b"s3pPLMBiTxaQ9kYGzzhZRbK+xOo=", handler.wfile.getvalue())
                    finally:
                        conn.interruptPipeRecv.close()
                        conn.interruptPipeSend.close()
