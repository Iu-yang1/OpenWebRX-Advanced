from collections import deque
from queue import Full
from threading import Condition


class ClientSendQueue:
    """Bounded FIFO; only pending primary FFT frames may be superseded."""

    def __init__(self, capacity=100, spectrum_limit=8):
        self.capacity = capacity
        self.spectrum_limit = spectrum_limit
        self.items = deque()
        self.condition = Condition()
        self.closed = False
        self.spectrum_count = 0
        self.dropped_spectrum = 0

    def put(self, data, spectrum=False):
        with self.condition:
            if self.closed:
                return False
            if (spectrum and self.spectrum_count >= self.spectrum_limit) or len(self.items) >= self.capacity:
                for index, (_, is_spectrum) in enumerate(self.items):
                    if is_spectrum:
                        del self.items[index]
                        self.spectrum_count -= 1
                        self.dropped_spectrum += 1
                        break
                else:
                    if spectrum:
                        self.dropped_spectrum += 1
                        return True
                    raise Full()
            if len(self.items) >= self.capacity:
                raise Full()
            self.items.append((data, spectrum))
            self.spectrum_count += int(spectrum)
            self.condition.notify()
            return True

    def get(self):
        with self.condition:
            while not self.items and not self.closed:
                self.condition.wait()
            if self.closed:
                return None
            data, spectrum = self.items.popleft()
            self.spectrum_count -= int(spectrum)
            return data

    def close(self):
        with self.condition:
            self.closed = True
            self.items.clear()
            self.spectrum_count = 0
            self.condition.notify_all()

    def stats(self):
        with self.condition:
            return len(self.items), self.spectrum_count, self.dropped_spectrum
