import threading
from queue import Full
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from owrx.client_send_queue import ClientSendQueue
from owrx.websocket import WebSocketConnection


class PartialSocket:
    def __init__(self):
        self.data = bytearray()
        self.blocked = False

    def send(self, view):
        if not self.blocked:
            self.blocked = True
            raise BlockingIOError()
        count = min(4096, len(view))
        self.data.extend(view[:count])
        return count


def connection():
    conn = WebSocketConnection.__new__(WebSocketConnection)
    conn.handler = SimpleNamespace(connection=PartialSocket())
    conn.sendLock = threading.Lock()
    conn.socketError = False
    conn.open = True
    conn.interruptPipeSend = None
    return conn


def ready(read, write, exceptional, timeout):
    return read, write, exceptional


class TestTransport(TestCase):
    def test_utf8_byte_length_and_partial_writes(self):
        conn = connection()
        payload = "结衣".encode("utf-8")
        with patch("owrx.websocket.select.select", side_effect=ready):
            self.assertTrue(conn.send("结衣"))
        self.assertEqual(conn.handler.connection.data, bytes([0x81, len(payload)]) + payload)

    def test_large_binary_frame(self):
        conn = connection()
        payload = b"x" * 65537
        with patch("owrx.websocket.select.select", side_effect=ready):
            self.assertTrue(conn.send(payload))
        self.assertEqual(conn.handler.connection.data, b"\x82\x7f" + len(payload).to_bytes(8, "big") + payload)

    def test_concurrent_frames_not_interleaved(self):
        conn = connection()
        a, b = b"a" * 8192, b"b" * 8192
        results = []
        with patch("owrx.websocket.select.select", side_effect=ready):
            threads = [threading.Thread(target=lambda p=p: results.append(conn.send(p))) for p in (a,b)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(2)
                self.assertFalse(thread.is_alive())
        self.assertEqual(results, [True, True])
        header = b"\x82\x7e\x20\x00"
        self.assertIn(bytes(conn.handler.connection.data), (header+a+header+b, header+b+header+a))


class TestQueue(TestCase):
    def test_fft_eviction_retains_control_order(self):
        queue = ClientSendQueue(capacity=4, spectrum_limit=2)
        queue.put("c1")
        queue.put("f1", spectrum=True)
        queue.put("c2")
        queue.put("f2", spectrum=True)
        queue.put("f3", spectrum=True)
        queue.put("c3")
        self.assertEqual(queue.stats(), (4, 1, 2))
        self.assertEqual([queue.get() for _ in range(4)], ["c1", "c2", "f3", "c3"])

    def test_control_only_overload(self):
        queue = ClientSendQueue(capacity=1, spectrum_limit=1)
        queue.put("control")
        queue.put("fft", spectrum=True)
        self.assertEqual(queue.stats(), (1, 0, 1))
        with self.assertRaises(Full):
            queue.put("another control")
        self.assertEqual(queue.get(), "control")

    def test_close_unblocks_reader(self):
        queue = ClientSendQueue()
        result = []
        thread = threading.Thread(target=lambda: result.append(queue.get()))
        thread.start()
        queue.close()
        thread.join(2)
        self.assertFalse(thread.is_alive())
        self.assertEqual(result, [None])
        self.assertFalse(queue.put("late"))
