import threading
import unittest
import numpy as np
from pycsdr.modules import Buffer
from pycsdr.types import Format
from owrx.observation import CaptureRequest
from owrx.observation_native import build_channel


class NativeObservationTest(unittest.TestCase):
    def test_direct_iq(self):
        import socket
        from types import SimpleNamespace
        from unittest.mock import Mock
        from owrx.observation_native import NativeObservation, SdrSourceState
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            source = Mock(advancedConnector=True)
            source.getProps.return_value = {"center_freq":546000000,"samp_rate":10000000}
            source.getPort.return_value = listener.getsockname()[1]
            source.addClient.side_effect = lambda c: c.onStateChange(SdrSourceState.RUNNING)
            channel = NativeObservation(source, SimpleNamespace(kind="iq", source_id="test"))
            self.addCleanup(channel.close)
            channel.open(threading.Event(), direct_iq=True)
            with listener.accept()[0] as peer:
                peer.settimeout(2)
                peer.sendall(b"12345678")
                self.assertEqual(channel.iq_socket.recv(8, socket.MSG_WAITALL), b"12345678")
                source.getBuffer.assert_not_called()
                channel.cancel()
                self.assertEqual(peer.recv(1), b"")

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

    def test_broadcast_fm_mono_and_stereo_signal(self):
        import time
        rate = 192000
        audio_rate = 48000
        center = 100000000
        t = np.arange(rate)/rate
        left = .25*np.sin(2*np.pi*1000*t)
        right = .25*np.sin(2*np.pi*1800*t)
        # Standard stereo pilot/subcarrier phase: positive 38 kHz slope
        # at every 19 kHz zero crossing (47 CFR 73.322).
        mpx = (left+right)/2 + (left-right)/2*np.sin(2*np.pi*38000*t) + .09*np.sin(2*np.pi*19000*t)
        x = (.4*np.exp(2j*np.pi*75000/rate*np.cumsum(mpx))).astype(np.complex64)
        for mode, channels in (("wfm",1),("bcfm",2)):
            with self.subTest(mode=mode):
                request = CaptureRequest.parse({"source_id":"fixture","kind":"af","mode":mode,
                    "frequency":center,"sample_rate":audio_rate,"low_cut":-85000,"high_cut":85000}, 1000000)
                chain = build_channel(request,rate,center)
                self.assertEqual(chain.getOutputFormat(), Format.SHORT if channels==1 else Format.COMPLEX_SHORT)
                source = Buffer(Format.COMPLEX_FLOAT)
                output = Buffer(chain.getOutputFormat())
                reader = output.getReader()
                chain.setWriter(output)
                chain.setReader(source.getReader())
                chunks = []
                done = threading.Event()
                def consume():
                    while not done.is_set():
                        data = reader.read()
                        if data is None:
                            break
                        chunks.append(bytes(data))
                        if sum(map(len,chunks)) >= 24000*channels*2:
                            done.set()
                thread = threading.Thread(target=consume,daemon=True)
                thread.start()
                try:
                    deadline = time.monotonic()+12
                    for start in range(0,len(x),4096):
                        if done.is_set():
                            break
                        while not done.is_set():
                            try:
                                source.write(x[start:start+4096].tobytes())
                                break
                            except BufferError:
                                self.assertLess(time.monotonic(),deadline)
                                time.sleep(.002)
                    self.assertTrue(done.wait(8))
                finally:
                    done.set()
                    reader.stop()
                    chain.stop()
                    thread.join(3)
                self.assertFalse(thread.is_alive())
                audio = np.frombuffer(b"".join(chunks),dtype="<i2").reshape(-1,channels)[-8192:].astype(float)
                spectrum = np.abs(np.fft.rfft(audio*np.hanning(len(audio))[:,None],axis=0))
                freqs = np.fft.rfftfreq(len(audio),1/audio_rate)
                a, b = np.argmin(abs(freqs-1000)), np.argmin(abs(freqs-1800))
                if channels == 1:
                    self.assertGreater(spectrum[a,0],1e4)
                    self.assertGreater(spectrum[b,0],1e4)
                else:
                    self.assertGreater(spectrum[a,0],2*spectrum[b,0])
                    self.assertGreater(spectrum[b,1],2*spectrum[a,1])
