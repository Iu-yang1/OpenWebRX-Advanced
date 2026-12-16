import threading
import unittest
import numpy as np
from pycsdr.modules import Buffer
from pycsdr.types import Format
from owrx.observation import CaptureRequest
from owrx.observation_native import build_channel


class NativeObservationTest(unittest.TestCase):
    def test_independent_if_and_af_chain(self):
        rate = 48000
        center = 14000000
        for kind, mode in (("if", "usb"), ("af", "usb"), ("af", "cw"), ("af", "sam")):
            with self.subTest(kind=kind, mode=mode):
                request = CaptureRequest.parse({"source_id":"fixture","kind":kind,"frequency":center+5000,
                    "sample_rate":12000,"mode":mode,"low_cut":-2700 if mode=="sam" else 300,"high_cut":2700}, 1000000)
                chain = build_channel(request, rate, center)
                source = Buffer(Format.COMPLEX_FLOAT)
                output = Buffer(chain.getOutputFormat())
                reader = output.getReader()
                chain.setWriter(output)
                chain.setReader(source.getReader())
                t = np.arange(48000) / rate
                x = (0.1*np.exp(2j*np.pi*6000*t)).astype(np.complex64)
                if mode == "sam":
                    x = ((0.1 + 0.03*np.cos(2*np.pi*1000*t))*np.exp(2j*np.pi*5000*t)).astype(np.complex64)
                chunks = []
                done = threading.Event()
                def consume():
                    while not done.is_set():
                        data = reader.read()
                        if data is None:
                            break
                        chunks.append(bytes(data))
                        if sum(map(len,chunks)) >= 6000*(8 if kind=="if" else 2):
                            done.set()
                thread = threading.Thread(target=consume, daemon=True)
                thread.start()
                try:
                    source.write(x.tobytes())
                    self.assertTrue(done.wait(8))
                finally:
                    done.set()
                    reader.stop()
                    chain.stop()
                    thread.join(3)
                self.assertFalse(thread.is_alive())
                values = np.frombuffer(b"".join(chunks), dtype="<c8" if kind=="if" else "<i2")
                self.assertGreater(len(values), 4000)
                values = values[-4096:]
                peak = np.argmax(np.abs(np.fft.fft(values * np.hanning(len(values)))))
                freq = np.fft.fftfreq(len(values), 1/12000)[peak]
                self.assertAlmostEqual(abs(freq), 1000, delta=5)
