"""Nonblocking, exact sample copies from an existing receiver graph."""
from queue import Queue, Empty, Full
from threading import Event, Lock
from uuid import uuid4
from weakref import WeakValueDictionary

_registry = WeakValueDictionary()
_registry_lock = Lock()


def register(manager):
    key = uuid4().hex
    with _registry_lock:
        _registry[key] = manager
    return key


def unregister(key):
    with _registry_lock:
        _registry.pop(key, None)


def resolve(key):
    with _registry_lock:
        manager = _registry.get(key) if isinstance(key,str) else None
    if manager is None:
        raise ValueError("Receiver session is not available")
    return manager


class TapHub:
    def __init__(self):
        self.lock = Lock()
        self.adapter = None
        self.generation = 0

    def attach(self, adapter):
        with self.lock:
            if adapter.generation != self.generation:
                raise ValueError("Receiver configuration changed before capture started")
            if self.adapter is not None:
                raise ValueError("Receiver already has a capture on this stage")
            self.adapter = adapter

    def detach(self, adapter):
        with self.lock:
            if self.adapter is adapter:
                self.adapter = None

    def invalidate(self, reason="receiver_configuration_changed"):
        with self.lock:
            self.generation += 1
            adapter, self.adapter = self.adapter, None
        if adapter is not None:
            adapter.fail(reason)

    def publish(self, data):
        with self.lock:
            adapter = self.adapter
        if adapter is not None:
            adapter.publish(data)


class TapAdapter:
    def __init__(self, hub, descriptor):
        self.hub = hub
        self.descriptor = descriptor
        self.generation = hub.generation
        self.queue = Queue(maxsize=32)
        self.halt = Event()
        self.error = None

    def open(self, halt):
        if halt.is_set() or self.halt.is_set():
            raise RuntimeError("Receiver capture cancelled")
        self.hub.attach(self)
        if self.halt.is_set():
            self.hub.detach(self)
            raise RuntimeError("Receiver capture cancelled")
        return self.descriptor

    def publish(self, data):
        if self.halt.is_set():
            return
        try:
            self.queue.put_nowait(bytes(data))
        except Full:
            self.fail("receiver_tap_backpressure")

    def fail(self, reason):
        self.error = reason
        self.halt.set()
        self.hub.detach(self)

    def read(self):
        while not self.halt.is_set():
            try:
                return self.queue.get(timeout=.1)
            except Empty:
                continue
        if self.error:
            raise RuntimeError(self.error)
        return None

    def cancel(self):
        self.halt.set()
        self.hub.detach(self)

    def close(self):
        self.cancel()
