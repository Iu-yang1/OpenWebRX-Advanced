import threading
import unittest

import numpy as np
from pycsdr.modules import Buffer
from pycsdr.types import Format, AgcProfile
from csdr.module.interference import AudioNotches, InterferenceModule, blank_impulses
from csdr.chain.analog import Am, NFm, Ssb
from csdr.chain.clientaudio import ClientAudioChain
from csdr.chain.fft import FftChain
from csdr.chain.selector import Selector


def transfer(module, format, samples, dtype, output_format=None):
    source = Buffer(format)
    sink = Buffer(output_format or format)
    output = sink.getReader()
    module.setWriter(sink)
    module.setReader(source.getReader())
    chunks = []
    target_bytes = len(samples) * np.dtype(dtype).itemsize

    def read():
        size = 0
        while size < target_bytes:
            data = output.read()
            if data is None:
                return
            part = bytes(data)
            chunks.append(part)
            size += len(part)

    thread = threading.Thread(target=read, daemon=True)
    thread.start()
    try:
        source.write(samples.tobytes())
        thread.join(5)
        if thread.is_alive():
            raise AssertionError("Native buffer pipeline did not produce output")
        return np.frombuffer(b"".join(chunks), dtype=dtype)
    finally:
        output.stop()
        module.stop()
        thread.join(2)


class TestNativeReceiver(unittest.TestCase):
    def test_if_noise_blanking_buffer(self):
        rng = np.random.default_rng(42)
        samples = (rng.normal(size=4096) + 1j*rng.normal(size=4096)).astype(np.complex64)
        samples[200] = 1000+1000j
        module = InterferenceModule(Format.COMPLEX_FLOAT, 12000, {"enabled":True,"threshold_db":30})
        result = transfer(module, Format.COMPLEX_FLOAT, samples, np.complex64)
        self.assertEqual(result.size, samples.size)
        self.assertEqual(result[200], 0)
        self.assertEqual(result[201], samples[201])

    def test_manual_notch_through_native_buffer(self):
        rate = 12000
        t = np.arange(rate, dtype=np.float64) / rate
        samples = (.4*np.sin(2*np.pi*1000*t)+.4*np.sin(2*np.pi*1700*t)).astype(np.float32)
        module = InterferenceModule(Format.FLOAT,rate,{"frequencies":[1000],"auto":False,"width":50})
        result = transfer(module,Format.FLOAT,samples,np.float32)
        tail = result[rate//2:]
        window = np.abs(np.fft.rfft(tail))
        self.assertLess(window[500], window[850] * 0.01)
        self.assertGreater(window[850], 500)

    def test_anf_tracks_persistent_tone(self):
        rate = 12000
        engine = AudioNotches(rate)
        engine.configure([], True, 50)
        rng = np.random.default_rng(4)
        t = np.arange(rate*2)/rate
        samples = (np.sin(2*np.pi*1000*t) + .05*rng.normal(size=t.size)).astype(np.float32)
        blocks = [engine.process(block) for block in np.array_split(samples, 8)]
        self.assertAlmostEqual(engine.auto_frequency,1000,delta=8)
        self.assertLess(np.std(blocks[-1]), .15)

    def test_native_chain_controls(self):
        selector = Selector(48000, 12000)
        try:
            selector.setNoiseBlanker(True,20)
            selector.setBandpass(-2500,2500)
            self.assertEqual(selector.indexOf(selector.noiseBlanker),2)
            self.assertEqual(selector.indexOf(selector.bandpass),3)
            selector.setNoiseBlanker(False,20)
            self.assertEqual(selector.indexOf(selector.bandpass),2)
            selector.setOutputRate(24000)
        finally:
            selector.stop()
        chain = ClientAudioChain(Format.FLOAT,12000,12000,"none",False,0)
        try:
            chain.setNotches({"frequencies":[1000],"auto":False,"width":50})
            self.assertIsNotNone(chain.converter.notches)
            chain.setNrThreshold(-5)
            chain.setInputRate(24000)
            self.assertIsNotNone(chain.converter.notches)
            self.assertEqual(chain.nrThreshold,-5)
            chain.setNotches({"frequencies":[],"auto":False,"width":50})
            self.assertIsNone(chain.converter.notches)
        finally:
            chain.stop()
        for demod in (Am(), NFm(12000), Ssb()):
            try:
                demod.agc.setProfile(AgcProfile.FAST)
            finally:
                demod.stop()

    def test_native_fft_format_switch(self):
        chain = FftChain(48000,1024,0,30,"none")
        try:
            self.assertEqual(chain.getOutputFormat(),Format.FLOAT)
            chain.setFps(60)
            chain.setCompression("adpcm")
            self.assertEqual(chain.getOutputFormat(),Format.CHAR)
            chain.setCompression("none")
            self.assertEqual(chain.getOutputFormat(),Format.FLOAT)
        finally:
            chain.stop()
