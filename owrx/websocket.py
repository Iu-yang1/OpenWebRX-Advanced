from owrx.jsons import Encoder
import base64
import hashlib
import json
from multiprocessing import Pipe
import select
import socket
import threading
import time
from abc import ABC, abstractmethod
from datetime import datetime
from ssl import SSLWantReadError, SSLWantWriteError

import logging

logger = logging.getLogger(__name__)

OPCODE_TEXT_MESSAGE = 0x01
OPCODE_BINARY_MESSAGE = 0x02
OPCODE_CLOSE = 0x08
OPCODE_PING = 0x09
OPCODE_PONG = 0x0A


class WebSocketException(IOError):
    pass


class IncompleteRead(WebSocketException):
    pass


class Drained(WebSocketException):
    pass


class Handler(ABC):
    @abstractmethod
    def handleTextMessage(self, connection, message: str):
        pass

    @abstractmethod
    def handleBinaryMessage(self, connection, data: bytes):
        pass

    @abstractmethod
    def handleClose(self):
        pass


class WebSocketConnection(object):
    connections = []

    @staticmethod
    def closeAll():
        for c in list(WebSocketConnection.connections):
            try:
                c.close()
            except Exception:
                logger.exception("exception while shutting down websocket connections")

    def __init__(self, handler, messageHandler: Handler):
        self.startTime = datetime.now()
        self.handler = handler
        self.handler.connection.setblocking(0)
        # Avoid batching small WebSocket writes on high-MSS proxy connections.
        self.handler.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.messageHandler = None
        self.setMessageHandler(messageHandler)
        self.lifecycleLock = threading.RLock()
        self.open = True
        self.socketError = False
        self.sendLock = threading.Lock()

        headers = {key.lower(): value for key, value in self.handler.headers.items()}
        if "upgrade" not in headers:
            raise WebSocketException("Upgrade header not found")
        if headers["upgrade"].lower() != "websocket":
            raise WebSocketException("Upgrade header does not contain expected value")
        if "sec-websocket-key" not in headers:
            raise WebSocketException("Websocket key not provided")

        ws_key = headers["sec-websocket-key"]
        shakey = hashlib.sha1()
        shakey.update("{ws_key}258EAFA5-E914-47DA-95CA-C5AB0DC85B11".format(ws_key=ws_key).encode())
        ws_key_toreturn = base64.b64encode(shakey.digest())
        self.handler.wfile.write(
            "HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: {0}\r\nCQ-CQ-de: HA5KFU\r\n\r\n".format(
                ws_key_toreturn.decode()
            ).encode()
        )
        self.interruptPipeRecv, self.interruptPipeSend = Pipe(duplex=False)
        self.pingTimer = None
        self.resetPing()

    def setMessageHandler(self, messageHandler: Handler):
        self.messageHandler = messageHandler

    def get_header(self, size, opcode):
        ws_first_byte = 0b10000000 | (opcode & 0x0F)
        if size > 2 ** 16 - 1:
            # frame size can be increased up to 2^64 by setting the size to 127
            # anything beyond that would need to be segmented into frames. i don't really think we'll need more.
            return bytes(
                [
                    ws_first_byte,
                    127,
                    (size >> 56) & 0xFF,
                    (size >> 48) & 0xFF,
                    (size >> 40) & 0xFF,
                    (size >> 32) & 0xFF,
                    (size >> 24) & 0xFF,
                    (size >> 16) & 0xFF,
                    (size >> 8) & 0xFF,
                    size & 0xFF,
                ]
            )
        elif size > 125:
            # up to 2^16 can be sent using the extended payload size field by putting the size to 126
            return bytes([ws_first_byte, 126, (size >> 8) & 0xFF, size & 0xFF])
        else:
            # 125 bytes binary message in a single unmasked frame
            return bytes([ws_first_byte, size])

    def send(self, data):
        # convenience
        if type(data) == dict:
            # allow_nan = False disallows NaN and Infinty to be encoded. Browser JSON will not parse them anyway.
            data = json.dumps(data, allow_nan=False, cls=Encoder)

        # string-type messages are sent as text frames
        if type(data) == str:
            payload = data.encode("utf-8")
            header = self.get_header(len(payload), OPCODE_TEXT_MESSAGE)
            data_to_send = header + payload
        # anything else as binary
        else:
            header = self.get_header(len(data), OPCODE_BINARY_MESSAGE)
            data_to_send = header + data

        return self._sendBytes(data_to_send)

    def _sendBytes(self, data_to_send):
        # The HTTP upgrade has completed; write directly to the nonblocking socket.
        # Unlike SocketIO.write/sendall, send() reports partial progress.
        with self.sendLock:
            if self.socketError:
                return False
            sock = self.handler.connection
            remaining = memoryview(data_to_send)
            deadline = time.monotonic() + 10
            want_read = False
            try:
                while remaining:
                    timeout = deadline - time.monotonic()
                    if timeout <= 0:
                        raise TimeoutError("WebSocket write stalled")
                    if want_read:
                        readable, _, _ = select.select([sock], [], [], timeout)
                        ready = readable
                    else:
                        _, writable, _ = select.select([], [sock], [], timeout)
                        ready = writable
                    if not ready:
                        raise TimeoutError("WebSocket write stalled")
                    try:
                        written = sock.send(remaining)
                    except SSLWantReadError:
                        want_read = True
                        continue
                    except (SSLWantWriteError, BlockingIOError):
                        want_read = False
                        continue
                    except InterruptedError:
                        continue
                    if written <= 0:
                        raise ConnectionError("WebSocket socket closed during write")
                    remaining = remaining[written:]
                    deadline = time.monotonic() + 10
                    want_read = False
            except (OSError, ValueError):
                logger.exception("WebSocket write failed")
                self.close(socketError=True)
        return self.open and not self.socketError

    def interrupt(self):
        with self.lifecycleLock:
            if self.interruptPipeSend is not None:
                self.interruptPipeSend.send(b"")

    def handle(self):
        WebSocketConnection.connections.append(self)
        try:
            self.read_loop()
        finally:
            logger.debug("websocket loop ended; shutting down")

            with self.lifecycleLock:
                self.open = False
                self.cancelPing()
                for name in ("interruptPipeSend", "interruptPipeRecv"):
                    pipe = getattr(self, name)
                    if pipe is not None:
                        pipe.close()
                        setattr(self, name, None)
            try:
                self.messageHandler.handleClose()
            except Exception:
                logger.exception("Exception while closing websocket handler")
            finally:
                try:
                    if not self.socketError:
                        self._sendBytes(self.get_header(0, OPCODE_CLOSE))
                finally:
                    if self in WebSocketConnection.connections:
                        WebSocketConnection.connections.remove(self)

    def _extract_frame(self, pending):
        if len(pending) < 2:
            return None
        opcode, size = pending[0] & 0x0F, pending[1] & 0x7F
        mask = bool(pending[1] & 0x80)
        offset = 2
        if size in (126, 127):
            width = 2 if size == 126 else 8
            if len(pending) < offset + width:
                return None
            size = int.from_bytes(pending[offset:offset + width], "big")
            offset += width
        if mask:
            if len(pending) < offset + 4:
                return None
            key = bytes(pending[offset:offset + 4])
            offset += 4
        if len(pending) < offset + size:
            return None
        data = bytes(pending[offset:offset + size])
        del pending[:offset + size]
        if mask:
            data = bytes(b ^ key[i % 4] for i, b in enumerate(data))
        return opcode, data

    def _handle_frame(self, opcode, data):
        if opcode == OPCODE_TEXT_MESSAGE:
            try:
                self.messageHandler.handleTextMessage(self, data.decode("utf-8"))
            except Exception:
                logger.exception("Exception in websocket handler handleTextMessage()")
        elif opcode == OPCODE_BINARY_MESSAGE:
            try:
                self.messageHandler.handleBinaryMessage(self, data)
            except Exception:
                logger.exception("Exception in websocket handler handleBinaryMessage()")
        elif opcode == OPCODE_PING:
            self.sendPong(data)
        elif opcode == OPCODE_PONG:
            return
        elif opcode == OPCODE_CLOSE:
            logger.debug("websocket close frame received; closing connection")
            self.open = False
        else:
            logger.warning("unsupported opcode: %s", opcode)

    def read_loop(self):
        if not self.open:
            return
        pending = bytearray()
        # Drain HTTP's buffered stream before select, including bytes already read
        # together with the upgrade request. Retain incomplete TCP frames.
        stream = self.handler.rfile
        read_some = getattr(stream, "read1", stream.read)
        while self.open:
            try:
                data = read_some(65536)
                if data is None or data == b"":
                    # BufferedReader.read1 can return empty on EAGAIN as well as
                    # EOF. A readable socket with an empty read means EOF.
                    ready, _, _ = select.select([self.interruptPipeRecv, stream], [], [], 15)
                    if self.interruptPipeRecv in ready:
                        return
                    if stream not in ready:
                        continue
                    data = read_some(65536)
                    if data is None:
                        continue
                    if not data:
                        self.close(socketError=True)
                        return
                self.resetPing()
                pending.extend(data)
                while self.open:
                    frame = self._extract_frame(pending)
                    if frame is None:
                        break
                    self._handle_frame(*frame)
            except (SSLWantReadError, BlockingIOError):
                ready, _, _ = select.select([self.interruptPipeRecv, stream], [], [], 15)
                if self.interruptPipeRecv in ready:
                    return
            except OSError:
                logger.exception("OSError while reading data; closing connection")
                self.close(socketError=True)

    def close(self, socketError: bool = False):
        with self.lifecycleLock:
            if socketError:
                self.socketError = True
            if not self.open:
                return
            self.open = False
            self.interrupt()

    def cancelPing(self):
        with self.lifecycleLock:
            if self.pingTimer:
                old = self.pingTimer
                self.pingTimer = None
                old.cancel()

    def resetPing(self):
        with self.lifecycleLock:
            self.cancelPing()
            if not self.open:
                return
            self.pingTimer = threading.Timer(30, self.sendPing)
            self.pingTimer.start()

    def sendPing(self):
        header = self.get_header(0, OPCODE_PING)
        self._sendBytes(header)
        self.resetPing()

    def sendPong(self, payload=b""):
        header = self.get_header(len(payload), OPCODE_PONG)
        self._sendBytes(header + payload)
