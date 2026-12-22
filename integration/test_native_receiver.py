import threading
import gc
from pathlib import Path
import unittest
import logging
from unittest.mock import Mock

import numpy as np
from pycsdr.modules import Buffer, Agc, ExecModule, Squelch, Limit
from csdr.chain import Chain
from csdr.module import PopenModule
import sys
from pycsdr.types import Format, AgcProfile
from csdr.module.interference import AudioNotches, InterferenceModule, blank_impulses
from csdr.chain.analog import Am, NFm, Ssb
from csdr.chain.clientaudio import ClientAudioChain
from csdr.chain.fft import FftChain
from csdr.chain.selector import Selector
from owrx.property import PropertyStack, PropertyLayer
from owrx.source.sdrplay import SdrplaySource


def transfer(module, format, samples, dtype, output_format=None, output_count=None):
    source = Buffer(format)
    sink = Buffer(output_format or format)
    output = sink.getReader()
    module.setWriter(sink)
    module.setReader(source.getReader())
    chunks = []
    target_bytes = (len(samples) if output_count is None else output_count) * np.dtype(dtype).itemsize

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


def ring_bytes():
    total = 0
    for line in Path("/proc/self/maps").read_text().splitlines():
        if "rw-s" in line and "/dev/zero" in line:
            first, last = line.split()[0].split("-")
            total += int(last, 16) - int(first, 16)
    return total


class TestNativeReceiver(unittest.TestCase):
    def test_native_binding_release_with_live_wrapper(self):
        gc.collect()
        before = ring_bytes()
        module = Limit(Format.FLOAT)
        for _ in range(64):
            source = Buffer(Format.FLOAT)
            sink = Buffer(Format.FLOAT)
            reader = source.getReader()
            module.setReader(reader)
            module.setWriter(sink)
            module.releaseBindings()
            del reader, source, sink
            self.assertEqual(ring_bytes(), before)
        module.stop()

    def test_native_bindings_released_on_object_destruction(self):
        source = Buffer(Format.FLOAT)
        reader = source.getReader()
        sink = Buffer(Format.FLOAT)
        before = sys.getrefcount(reader), sys.getrefcount(sink)
        for _ in range(32):
            worker = Limit(Format.FLOAT)
            worker.setReader(reader)
            worker.setWriter(sink)
            worker.stop()
            del worker
        gc.collect()
        self.assertEqual((sys.getrefcount(reader), sys.getrefcount(sink)), before)

    def test_demodulator_churn_releases_native_mappings(self):
        gc.collect()
        baseline = ring_bytes()
        retained = []
        from owrx.dsp import ClientDemodulatorChain
        for _ in range(8):
            chain = ClientDemodulatorChain(NFm(12000), 250000, 12000, 48000,
                                           "none", False, 0, Mock())
            source, sink = Buffer(Format.COMPLEX_FLOAT), Buffer(Format.SHORT)
            chain.setReader(source.getReader())
            chain.setWriter(sink)
            chain.setBandpass(-4500, 4500)
            for factory in (Am, Ssb, lambda: NFm(12000)) * 4:
                retained.append(chain.demodulator)
                chain.stopDemodulator()
                chain.setDemodulator(factory())
                source.write(np.ones(16384, dtype=np.complex64).tobytes())
            chain.stop()
            del chain, source, sink
            gc.collect()
            self.assertEqual(ring_bytes(), baseline)
        self.assertEqual(len(retained), 96)

    def test_squelch_releases_power_writer(self):
        writer = Buffer(Format.FLOAT)
        before = sys.getrefcount(writer)
        for _ in range(64):
            squelch = Squelch(Format.COMPLEX_FLOAT, 1024, 1, 0, 5120, 1)
            squelch.setPowerWriter(writer)
            self.assertEqual(sys.getrefcount(writer), before + 1)
            squelch.stop()
            del squelch
        gc.collect()
        self.assertEqual(sys.getrefcount(writer), before)

    def test_mirrored_buffer_wrap_and_release(self):
        def mapped_bytes():
            total = 0
            for line in Path("/proc/self/maps").read_text().splitlines():
                fields = line.split()
                if fields[1] == "rw-s" and "/dev/zero" in line:
                    first, last = fields[0].split("-")
                    total += int(last, 16) - int(first, 16)
            return total

        size = 65536
        block = bytes(range(256)) * 100
        gc.collect()
        before = mapped_bytes()
        for _ in range(64):
            buf = Buffer(Format.CHAR, size)
            reader = buf.getReader()
            for _ in range(4):
                buf.write(block)
                self.assertEqual(bytes(reader.read()), block)
            reader.stop()
            del reader, buf
        gc.collect()
        self.assertEqual(mapped_bytes(), before)

    def test_satellite_service_mode_and_sample_rate(self):
        from unittest.mock import patch
        from tempfile import TemporaryDirectory
        from owrx.config.core import CoreConfig
        from owrx.modes import Modes
        from owrx.service import ServiceHandler
        from csdr.satdump import live_command

        handler = ServiceHandler.__new__(ServiceHandler)
        cases = (("meteor-lrpt", 150000, "meteor_m2-x_lrpt"),
                 ("meteor-lrpt-80k", 200000, "meteor_m2-x_lrpt_80k"),
                 ("elektro-lrit", 1000000, "elektro_lrit"))
        with TemporaryDirectory() as directory, patch.object(CoreConfig, "sharedConfig", None):
            config = Path(directory) / "core.conf"
            config.write_text(f"[core]\ndata_directory={directory}\ntemporary_directory={directory}\n")
            CoreConfig.load(config)
            with patch("csdr.chain.satellite.SatDumpModule") as module:
                for key, rate, pipeline in cases:
                    mode = next(m for m in Modes.getModes() if m.modulation == key)
                    self.assertTrue(mode.is_service())
                    self.assertGreaterEqual(mode.get_bandwidth(), rate)
                    decoder = handler._getSecondaryDemodulator(key)
                    self.assertEqual(decoder.getFixedAudioRate(), rate)
                    self.assertEqual(module.call_args.kwargs["mode"], pipeline)
                    self.assertEqual(module.call_args.kwargs["sampleRate"], rate)
                    self.assertTrue(Path(module.call_args.kwargs["outFolder"]).is_relative_to(directory))
                    self.assertGreater(module.call_args.kwargs["options"]["start_timestamp"], 0)
                    decoder.stop()
        command = live_command("meteor_m2-x_lrpt_80k", 200000, 137900000, "/tmp/replay")
        self.assertEqual(command[command.index("--file_path") + 1], "/dev/stdin")
        self.assertEqual(command[command.index("--baseband_type") + 1], "cf32")

    def test_if_noise_blanking_buffer(self):
        rng = np.random.default_rng(42)
        samples = (rng.normal(size=4096) + 1j*rng.normal(size=4096)).astype(np.complex64)
        samples[200] = 1000+1000j
        module = InterferenceModule(Format.COMPLEX_FLOAT, 12000, {"enabled":True,"threshold_db":30})
        result = transfer(module, Format.COMPLEX_FLOAT, samples, np.complex64)
        self.assertEqual(result.size, samples.size)
        self.assertEqual(result[200], 0)
        self.assertEqual(result[201], samples[201])
        stats = module.getStats()
        self.assertEqual(stats["samples"], len(samples))
        self.assertEqual(stats["blanked"], 1)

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

    def test_gain_query_fragmentation_and_stale_reply(self):
        import socket
        import json
        from owrx.source.gain_query import GainQuery
        client, server = socket.socketpair()
        def respond():
            with server:
                request = b""
                while b"\n" not in request:
                    request += server.recv(1024)
                nonce = request.strip().split(b":", 1)[1]
                server.sendall(b'old:{"supported":false}\n')
                response = nonce+b":"+json.dumps({"supported":True,"gains":{"RFGR":{"value":2,"min":0,"max":3}}}).encode()+b"\n"
                server.sendall(response[:7])
                server.sendall(response[7:])
        thread = threading.Thread(target=respond)
        thread.start()
        with client:
            state = GainQuery().read(client)
        thread.join(2)
        self.assertEqual(state["gains"]["RFGR"]["max"], 3)

    def test_private_soapy_driver_readback(self):
        import os
        import socket
        import subprocess
        import time
        import tempfile
        from owrx.source.gain_query import GainQuery
        plugin = os.environ.get("OWRX_SOAPY_TEST_PLUGIN")
        if not plugin:
            self.skipTest("Native Soapy driver fixture is built in core package job")
        binary = "/usr/lib/openwebrx-advanced/soapy_connector_advanced"
        def port():
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                return sock.getsockname()[1]
        control, data = port(), port()
        with tempfile.TemporaryDirectory() as iqdir, tempfile.TemporaryFile() as log:
            proc = subprocess.Popen([binary, "-d", "driver=owrxgain_test", "-p", str(data),
                "-c", str(control), "-f", "145000000", "-s", "250000", "-g", "IFGR=40"],
                stdout=log, stderr=log, env={**os.environ, "OWRX_IQ_DIR":iqdir, "SOAPY_SDR_PLUGIN_PATH":plugin})
            try:
                sock = None
                for _ in range(60):
                    if proc.poll() is not None:
                        break
                    try:
                        sock = socket.create_connection(("127.0.0.1", control), timeout=.2)
                        break
                    except OSError:
                        time.sleep(.1)
                if sock is None:
                    log.seek(0)
                    self.fail(log.read().decode(errors="replace"))
                with sock:
                    query = GainQuery()
                    state = query.read(sock, timeout=2)
                    self.assertTrue(state["supported"], state)
                    self.assertEqual(state["hardware"], "Synthetic-RSP1")
                    self.assertEqual(state["gains"]["RFGR"]["max"], 3)
                    sock.sendall(b"rf_gain:auto\nrf")
                    sock.sendall(b"gr:2\nsettings:agc_setpoint=-40\n")
                    state = query.read(sock, timeout=2)
                    self.assertTrue(state["agc"], state)
                    self.assertEqual(state["gains"]["RFGR"]["value"], 2)
                    self.assertEqual(state["settings"]["agc_setpoint"]["value"], "-40")
                    sock.sendall(b"rf_gain:IFGR=35\ncenter_freq:7000000\n")
                    state = query.read(sock, timeout=2)
                    self.assertFalse(state["agc"])
                    self.assertEqual(state["gains"]["IFGR"]["value"], 35)
                    self.assertEqual(state["gains"]["RFGR"]["max"], 4)
                    import json
                    base = Path(iqdir) / f"iq-{proc.pid}"
                    base.with_suffix(".request").mkdir()
                    done = base.with_suffix(".done")
                    for _ in range(100):
                        if done.exists():
                            break
                        time.sleep(.1)
                    meta = json.loads((done / "capture.json").read_text())
                    self.assertEqual(meta["samples"], 750000)
                    self.assertEqual(meta["format"], "CF32")
                    iq = np.fromfile(done / "samples.iq", dtype="<f4")
                    self.assertEqual(iq.size, 1500000)
                    self.assertTrue(np.all(iq == np.float32(.01)))
            finally:
                proc.terminate()
                try:
                    proc.wait(3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()

    def test_native_simd_and_rnnoise(self):
        import os
        import time
        from csdr.module.native_dsp import correct_iq, backend, kernels
        from csdr.module.neural_nr import NeuralNR, available
        if not kernels() or not available():
            if os.environ.get("OWRX_REQUIRE_NATIVE_DSP") == "1":
                self.fail("Required packaged native DSP library missing")
            self.skipTest("Optional native libraries not installed")
        rng = np.random.default_rng(73)
        x = (rng.normal(size=1000003)+1j*rng.normal(size=1000003)).astype(np.complex64)
        reference = correct_iq(x, 2, 7, reference=True)
        start = time.perf_counter()
        result = correct_iq(x, 2, 7)
        speed = len(x)/(time.perf_counter()-start)
        np.testing.assert_allclose(result, reference, rtol=1e-6, atol=1e-6)
        self.assertGreater(speed, 2e6)
        print("Native IQ backend", backend(), "samples/s", speed)
        for rate in (12000, 44100, 48000):
            t = np.arange(rate*2)/rate
            audio = (.15*np.sin(2*np.pi*180*t)+.03*rng.normal(size=t.size)).astype(np.float32)
            nr = NeuralNR(rate)
            self.assertIsNone(nr.error)
            dry = np.concatenate([nr.process(b, 0.) for b in np.array_split(audio, 137)])
            delay = round(rate*nr.delay_ms/1000)
            np.testing.assert_array_equal(dry[delay:], audio[:-delay])
            nr = NeuralNR(rate)
            wet = np.concatenate([nr.process(b, 1.) for b in np.array_split(audio, 137)])
            self.assertEqual(wet.size, audio.size)
            self.assertTrue(np.all(np.isfinite(wet)))
            self.assertGreater(np.std(wet[rate:]), 1e-6)
            self.assertTrue(0 <= nr.vad <= 1)

    def test_neural_resampler_reuses_exact_fir(self):
        from scipy.signal import resample_poly
        from csdr.module.neural_nr import FrameResampler, resampling_taps
        rng = np.random.default_rng(84)
        for source, target in ((12000,48000),(48000,12000),(44100,48000),(11025,48000),(48000,22050)):
            from math import gcd
            segments = gcd(source, 100)
            if target % segments:
                segments = gcd(segments, target)
            a = FrameResampler(source,target,segments)
            b = FrameResampler(source,target,segments)
            self.assertIs(a.taps,b.taps)
            self.assertIs(a.taps,resampling_taps(a.up,a.down))
            self.assertFalse(a.taps.flags.writeable)
            for _ in range(8):
                x = rng.standard_normal(a.source).astype(np.float32)
                context = np.concatenate((a.history,x))
                expected = resample_poly(context,a.up,a.down)[a.target:2*a.target]
                np.testing.assert_array_equal(a.push(x), expected)

    def test_deepfilter_native_stream_and_state(self):
        import os
        from csdr.module.deepfilter_nr import DeepFilterNR, available
        from csdr.module.advanced_dsp import AudioEngine
        from owrx.advanced_dsp import DEFAULT_AUDIO
        if not available():
            if os.environ.get("OWRX_REQUIRE_DEEPFILTER") == "1":
                self.fail("Required DeepFilterNet native library is missing")
            self.skipTest("Optional DeepFilterNet native library not installed")
        rng = np.random.default_rng(73)
        for rate in (11025, 12000, 22050, 44100, 48000):
            t = np.arange(rate)/rate
            audio = (.15*np.sin(2*np.pi*180*t)*(.5+.5*np.sin(2*np.pi*3*t))
                     + .02*rng.normal(size=len(t))).astype(np.float32)
            audio[rate//3:rate//2] = 0
            nr = DeepFilterNR(rate)
            wet = np.concatenate([nr.process(b, 1.) for b in np.array_split(audio, 89)])
            self.assertTrue(nr.active, nr.error)
            self.assertEqual(nr.frames, 100)
            self.assertEqual(len(wet), len(audio))
            self.assertTrue(np.isfinite(wet).all())
            self.assertGreater(nr.delay_samples, 0)
            dry_nr = DeepFilterNR(rate)
            dry = np.concatenate([dry_nr.process(b, 0.) for b in np.array_split(audio, 37)])
            self.assertTrue(dry_nr.active, dry_nr.error)
            self.assertEqual(nr.delay_samples, dry_nr.delay_samples)
            delay = nr.delay_samples
            np.testing.assert_array_equal(dry[delay:], audio[:-delay])
        rate = 12000
        audio = rng.normal(0, .05, size=rate).astype(np.float32)
        config = {**DEFAULT_AUDIO, "nr": "deepfilternet", "strength": 1.}
        engine = AudioEngine(rate, True, config)
        x = audio.astype(np.complex64)
        result = engine.process(x)
        left, right = [channel.nr for channel in engine.channels]
        self.assertTrue(left.active and right.active, engine.stats())
        self.assertIsNot(left, right)
        self.assertNotEqual(left.state, right.state)
        self.assertTrue(np.isfinite(result).all())
        self.assertTrue(np.allclose(result.imag, 0, atol=1e-6))
        engine.configure({**config, "strength": .4, "eq_mid": 3})
        self.assertIs(engine.channels[0].nr, left)
        self.assertIs(engine.channels[1].nr, right)
        self.assertEqual(engine.stats()["inference_frames"], 200)
        engine.configure({**DEFAULT_AUDIO, "nr": "off"})
        self.assertIsNone(engine.channels[0].nr)
        self.assertIsNone(left.state)
        self.assertIsNone(right.state)
        from csdr.module.interference import EnhancementModule
        module = EnhancementModule(Format.FLOAT, rate, config, "audio")
        module.process(audio, config)
        retained = module.processor.channels[0].nr
        self.assertTrue(retained.active)
        module.stop()
        self.assertIsNone(retained.state)
        self.assertIsNone(module.processor)

    def test_deepfilter_optional_library_bypass(self):
        from unittest.mock import patch
        from csdr.module.deepfilter_nr import DeepFilterNR
        with patch("csdr.module.deepfilter_nr.library", return_value=None):
            nr = DeepFilterNR(12000)
            x = np.linspace(-.1,.1,123,dtype=np.float32)
            np.testing.assert_array_equal(nr.process(x, 1.), x)
            self.assertFalse(nr.active)
            self.assertIsNotNone(nr.error)

    def test_native_agc_custom_actual_gain(self):
        from owrx.advanced_dsp import DEFAULT_AGC, agc_coefficients
        from csdr.chain.analog import select_receiver_agc
        from csdr.chain.analog import Ssb
        rate = 12000
        config = {**DEFAULT_AGC, "max_gain_db": 20, "reference_db": -6, "release_ms": 20}
        agc = Agc(Format.FLOAT)
        agc.configure(*agc_coefficients(config, rate))
        agc.setInitialGain(1.)
        samples = np.full(rate, .05, dtype=np.float32)
        result = transfer(agc, Format.FLOAT, samples, np.float32, output_count=len(samples)-100)
        self.assertAlmostEqual(agc.getGain(), 10, delta=.2)
        self.assertAlmostEqual(float(np.mean(result[-1000:])), .5, delta=.02)
        demod = Ssb()
        try:
            self.assertEqual(select_receiver_agc(demod, "Custom", config, rate), "Custom")
            self.assertTrue(hasattr(demod.agc, "getGain"))
            self.assertEqual(select_receiver_agc(demod, "Fast"), "Fast")
            self.assertFalse(demod.agcCustom)
        finally:
            demod.stop()

    def test_sam_carrier_offset_and_fade(self):
        from csdr.module.sam import CarrierTracker
        from csdr.chain.analog import SAm
        rate = 12000
        t = np.arange(rate*2)/rate
        reference = .3*np.sin(2*np.pi*800*t)
        x = ((1+reference)*np.exp(2j*np.pi*75*t)).astype(np.complex64)
        tracker = CarrierTracker(rate, 150)
        result = np.concatenate([tracker.process(b) for b in np.array_split(x, 80)])
        self.assertAlmostEqual(tracker.frequency, 75, delta=1)
        self.assertTrue(tracker.locked)
        self.assertGreater(np.corrcoef(result[rate:].real, reference[rate:])[0,1], .98)
        self.assertTrue(np.all(np.isfinite(tracker.process(np.zeros(rate, np.complex64)))))
        demod = SAm(rate)
        try:
            demod.setCarrierTracking({"enabled": True, "bandwidth_hz": 150})
            self.assertTrue(demod.carrierStats()["active"])
            demod.setSampleRate(24000)
            self.assertEqual(demod.workers[0].rate, 24000)
            demod.setCarrierTracking({"enabled": False, "bandwidth_hz": 100})
            self.assertFalse(demod.carrierStats()["active"])
        finally:
            demod.stop()

    def test_sync_selectable_sideband_and_block_continuity(self):
        from csdr.module.sam import CarrierTracker
        from csdr.chain.analog import Am
        rate = 12000
        t = np.arange(rate*2)/rate
        x = ((1+.18*np.exp(2j*np.pi*800*t)+.2*np.exp(-2j*np.pi*1400*t))
             *np.exp(2j*np.pi*40*t)).astype(np.complex64)
        for side, wanted, rejected in (("usb",800,1400),("lsb",1400,800)):
            tracker = CarrierTracker(rate,100,side)
            audio = np.concatenate([tracker.process(b).real for b in np.array_split(x,97)])[rate:]
            spectrum = np.abs(np.fft.rfft((audio-audio.mean())*np.hanning(rate)))
            self.assertTrue(tracker.locked)
            self.assertGreater(spectrum[wanted], 20*spectrum[rejected])
            self.assertAlmostEqual(tracker.frequency,40,delta=1)
        demod = Am()
        try:
            demod.setSampleRate(rate)
            demod.setCarrierTracking({"enabled":True,"bandwidth_hz":100,"sideband":"usb"})
            self.assertTrue(demod.carrierStats()["active"])
            demod.setCarrierTracking({"enabled":False,"bandwidth_hz":100})
            self.assertFalse(demod.carrierStats()["active"])
        finally:
            demod.stop()

    def test_adaptive_sync_and_sideband_scan(self):
        from csdr.module.sam import CarrierTracker, AdaptiveCarrierTracker
        rate = 12000
        t = np.arange(2*rate)/rate
        for side, sign in (("usb",1),("lsb",-1)):
            for tone in (300,600,1000,1800,2600,3000):
                x = (1+.12*np.exp(sign*2j*np.pi*tone*t)+.12*np.exp(-sign*2j*np.pi*(tone+110)*t)).astype(np.complex64)
                tracker = CarrierTracker(rate,40,side)
                y = np.concatenate([tracker.process(b).real for b in np.array_split(x,80)])[rate:]
                spec = np.abs(np.fft.rfft((y-y.mean())*np.hanning(rate)))
                self.assertGreater(spec[tone],10*spec[tone+110],(side,tone))
        x = ((1+.25*np.cos(2*np.pi*900*t))*np.exp(2j*np.pi*75*t)).astype(np.complex64)
        tracker = AdaptiveCarrierTracker(rate,40)
        y = np.concatenate([tracker.process(b).real for b in np.array_split(x,113)])
        self.assertTrue(tracker.locked)
        self.assertAlmostEqual(tracker.frequency,75,delta=5)
        self.assertGreater(np.corrcoef(y[rate:],np.cos(2*np.pi*900*t[rate:]))[0,1],.9)
        self.assertTrue(np.all(np.isfinite(tracker.process(np.zeros(rate,np.complex64)))))
        self.assertFalse(tracker.locked)
        # Common AM audio plus a dominant uncorrelated lower sideband tone.
        auto = CarrierTracker(rate,40,"auto")
        x = (1+.2*np.cos(2*np.pi*900*t)+.5*np.exp(-2j*np.pi*1700*t)).astype(np.complex64)
        y = np.concatenate([auto.process(b).real for b in np.array_split(x,80)])[rate:]
        self.assertEqual(auto.selected_sideband,"usb")
        spec = np.abs(np.fft.rfft((y-y.mean())*np.hanning(rate)))
        self.assertGreater(spec[900],5*spec[1700])

    def test_advanced_audio_kernels(self):
        from csdr.module.advanced_dsp import AudioEngine, SpectralNR, AdaptiveNR, Leveler
        from owrx.advanced_dsp import DEFAULT_AUDIO
        rate = 12000
        rng = np.random.default_rng(721)
        t = np.arange(rate*3)/rate
        tone = .3*np.sin(2*np.pi*700*t)
        noise = .12*rng.normal(size=t.size)
        mixed = tone+noise
        engine = AudioEngine(rate, False, {**DEFAULT_AUDIO, "apf": 700, "apf_width": 80})
        output = np.concatenate([engine.process(b) for b in np.array_split(mixed, 31)])
        self.assertEqual(len(output), len(mixed))
        self.assertLess(np.std(output[rate:]-tone[rate:]), np.std(noise[rate:]))
        adaptive = AdaptiveNR(rate)
        output = np.concatenate([adaptive.process(b, .9) for b in np.array_split(mixed, 29)])
        self.assertLess(np.std(output[rate:]-tone[rate:]), np.std(noise[rate:]))
        spectral = SpectralNR(rate)
        x = np.concatenate((noise[:rate], mixed))
        output = np.concatenate([spectral.process(b, .85) for b in np.array_split(x, 49)])
        delay = 2*spectral.hop
        self.assertEqual(len(output), len(x))
        clean = tone[rate:-delay]
        denoised = output[2*rate+delay:]
        self.assertLess(np.std(denoised-clean), np.std(noise[rate:-delay])*.8)
        self.assertGreater(np.dot(denoised, clean)/np.dot(clean, clean), .9)
        leveler = Leveler(rate)
        config = {**DEFAULT_AUDIO, "release_ms": 100, "hang_ms": 0}
        output = leveler.process(np.full(rate, .01), config)
        self.assertAlmostEqual(float(np.mean(output[-1000:])), 10**(-18/20), delta=.003)

    def test_complex_if_and_stereo_enhancement(self):
        from csdr.module.advanced_dsp import IfEngine, AudioEngine
        from owrx.advanced_dsp import DEFAULT_IF, DEFAULT_AUDIO
        rate = 12000
        t = np.arange(rate*2)/rate
        useful = np.exp(2j*np.pi*1700*t)
        interference = np.exp(-2j*np.pi*1000*t)
        config = {**DEFAULT_IF, "notch": True, "notch_hz": -1000, "notch_width": 100}
        output = IfEngine(rate, config).process(useful+interference)
        tail = output[rate:]
        spectrum = np.abs(np.fft.fft(tail))
        self.assertLess(spectrum[-1000], spectrum[1700]*.01)
        self.assertGreater(spectrum[1700], rate*.9)
        dc = IfEngine(rate, {**DEFAULT_IF, "dc": True}).process(np.ones(rate, np.complex64))
        self.assertLess(np.max(np.abs(dc[-1000:])), .001)
        phase = np.deg2rad(7)
        corrupted = useful.real+1j*10**(2/20)*(useful.imag*np.cos(phase)+useful.real*np.sin(phase))
        corrected = IfEngine(rate, {**DEFAULT_IF, "iq_gain_db": 2, "iq_phase_deg": 7}).process(corrupted)
        np.testing.assert_allclose(corrected, useful, atol=1e-6)
        x = np.ones(4096, np.complex64)
        x[200:203] = 100
        engine = IfEngine(rate, {**DEFAULT_IF, "wide_nb": True})
        np.testing.assert_allclose(engine.process(x), np.ones_like(x))
        self.assertEqual(engine.stats()["blanked"], 3)
        stereo = AudioEngine(rate, True, {**DEFAULT_AUDIO, "leveler": True, "release_ms": 100})
        audio = (.02*np.sin(2*np.pi*700*t)*(1+2j)).astype(np.complex64)
        output = stereo.process(audio)
        np.testing.assert_allclose(output.imag, 2*output.real, atol=1e-6)

    def test_adaptive_anf_auto_iq_and_stereo_notch(self):
        from csdr.module.advanced_dsp import AdaptiveNR, IfEngine
        from csdr.module.interference import StereoNotchModule
        from owrx.advanced_dsp import DEFAULT_IF
        rate = 12000
        t = np.arange(rate*3)/rate
        tone = .5*np.sin(2*np.pi*900*t)
        canceller = AdaptiveNR(rate)
        residual = np.concatenate([canceller.process(b, 1., reject=True) for b in np.array_split(tone, 30)])
        self.assertLess(np.std(residual[-rate:]), np.std(tone[-rate:])*.1)
        rng = np.random.default_rng(7)
        i, q = rng.normal(size=rate*4), rng.normal(size=rate*4)
        phase = np.deg2rad(8)
        x = i + 1j*10**(2/20)*(q*np.cos(phase)+i*np.sin(phase))
        engine = IfEngine(rate, {**DEFAULT_IF, "iq_auto": True})
        y = np.concatenate([engine.process(b) for b in np.array_split(x, 40)])
        self.assertAlmostEqual(engine.stats()["iq_gain_db"], 2, delta=.4)
        self.assertAlmostEqual(engine.stats()["iq_phase_deg"], 8, delta=2)
        self.assertLess(abs(np.corrcoef(y[-rate:].real, y[-rate:].imag)[0,1]), .05)
        stereo = (tone+1j*tone).astype(np.complex64)
        notch = StereoNotchModule(rate, {"frequencies": [900], "auto": False, "width": 80})
        result = transfer(notch, Format.COMPLEX_FLOAT, stereo[:rate], np.complex64)
        self.assertLess(np.std(result[rate//2:].real), .01)
        self.assertLess(np.std(result[rate//2:].imag), .01)

    def test_advanced_stages_and_native_agc_bypass(self):
        from owrx.advanced_dsp import DEFAULT_AUDIO, DEFAULT_IF
        from csdr.chain.analog import select_receiver_agc
        from pycsdr.modules import Gain
        selector = Selector(48000, 12000)
        try:
            config = {**DEFAULT_IF, "wide_nb": True, "notch": True, "notch_hz": 1200}
            selector.setEnhancement(config)
            selector.setNoiseBlanker(True, 20)
            selector.setBandpass(-2500, 2500)
            self.assertEqual(selector.indexOf(selector.frontEnhancement), 0)
            self.assertLess(selector.indexOf(selector.decimation), selector.indexOf(selector.ifEnhancement))
            self.assertLess(selector.indexOf(selector.ifEnhancement), selector.indexOf(selector.bandpass))
            selector.setOutputRate(24000)
            self.assertEqual(selector.ifEnhancement.rate, 24000)
            selector.setEnhancement(DEFAULT_IF)
            self.assertIsNone(selector.frontEnhancement)
            self.assertIsNone(selector.ifEnhancement)
        finally:
            selector.stop()
        for format in (Format.SHORT, Format.COMPLEX_SHORT):
            audio = ClientAudioChain(format, 12000, 12000, "none", False, 0)
            try:
                audio.setEnhancement({**DEFAULT_AUDIO, "highpass": 300})
                self.assertIsNotNone(audio.converter.enhancement)
                self.assertEqual(audio.getOutputFormat(), format)
                audio.setEnhancement(DEFAULT_AUDIO)
                self.assertIsNone(audio.converter.enhancement)
            finally:
                audio.stop()
        for demod in (Am(), NFm(12000), Ssb()):
            try:
                self.assertEqual(select_receiver_agc(demod, "Off"), "Off")
                self.assertIsInstance(demod.agc, Gain)
                self.assertEqual(select_receiver_agc(demod, "Fast"), "Fast")
                self.assertIsInstance(demod.agc, Agc)
            finally:
                demod.stop()

    def test_short_audio_dsp_preserves_pcm_format(self):
        from csdr.chain.clientaudio import Converter
        rate = 12000
        for nr, notches in ((True, None), (False, {"frequencies": [1000], "auto": False, "width": 50})):
            converter = Converter(Format.SHORT, rate, rate, nr, 0, notches)
            try:
                self.assertEqual(converter.getOutputFormat(), Format.SHORT)
            finally:
                converter.stop()
        t = np.arange(rate) / rate
        samples = (10000*np.sin(2*np.pi*1000*t) + 10000*np.sin(2*np.pi*1700*t)).astype(np.int16)
        converter = Converter(Format.SHORT, rate, rate, False, 0,
                              {"frequencies": [1000], "auto": False, "width": 50})
        result = transfer(converter, Format.SHORT, samples, np.int16)
        self.assertEqual(result.size, samples.size)
        spectrum = np.abs(np.fft.rfft(result[rate//2:]))
        self.assertLess(spectrum[500], spectrum[850]*0.01)
        self.assertGreater(spectrum[850], 1000000)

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

    def test_native_agc_profiles_change_recovery_rate(self):
        # Native AGC requires 100 look-ahead samples. Use a constant low-level
        # signal so the gain ramp is determined by the selected decay rate.
        samples = np.full(4096, 0.001, dtype=np.float32)
        levels = {}
        for profile in (AgcProfile.SLOW, AgcProfile.FAST):
            agc = Agc(Format.FLOAT)
            agc.setProfile(profile)
            agc.setInitialGain(1.0)
            result = transfer(agc, Format.FLOAT, samples, np.float32,
                              output_count=len(samples) - 100)
            levels[profile] = float(np.mean(np.abs(result[-200:])))
        self.assertGreater(levels[AgcProfile.FAST], 5 * levels[AgcProfile.SLOW])

    def test_sdrplay_runtime_gain_connector_commands(self):
        # Real property wiring and connector serialization; only hardware I/O is mocked.
        source = SdrplaySource.__new__(SdrplaySource)
        source.commandMapper = None
        source.modificationLock = threading.RLock()
        source.monitor = object()
        source.controlSocket = Mock()
        source.logger = logging.getLogger("test-sdrplay")
        source.deviceGainDefaults = PropertyLayer(rf_gain=40, rfgain_sel=0)
        source.runtimeGains = PropertyLayer()
        source.props = PropertyStack()
        source.props.addLayer(2, source.deviceGainDefaults)
        source.props.addLayer(-1, source.runtimeGains)
        source.sdrProps = source.props.filter(*source.getEventNames())
        source.wireEvents()

        source.setRuntimeGain("rfgain_sel", 2)
        source.controlSocket.sendall.assert_called_with(b"settings:rfgain_sel=2\n")
        source.setRuntimeGain("rf_gain", 30)
        source.controlSocket.sendall.assert_called_with(b"rf_gain:IFGR=30\n")
        before = source.controlSocket.sendall.call_count
        self.assertEqual(source.setRuntimeGain("rf_gain", 30), "sent")
        self.assertEqual(source.controlSocket.sendall.call_count, before + 1)
        source.setRuntimeGain("rf_gain", "auto")
        source.controlSocket.sendall.assert_called_with(b"rf_gain:auto\n")
        self.assertEqual(source.deviceGainDefaults["rf_gain"], 40)
        self.assertEqual(source.deviceGainDefaults["rfgain_sel"], 0)
        self.assertEqual(source.props["rf_gain"], "auto")
        self.assertEqual(source.props["rfgain_sel"], 2)
        before = source.controlSocket.sendall.call_count
        for key, value in (("rf_gain", 60), ("rfgain_sel", 28), ("rf_gain", True)):
            with self.assertRaises(ValueError):
                source.setRuntimeGain(key, value)
        self.assertEqual(source.controlSocket.sendall.call_count, before)
        source.controlSocket.sendall.side_effect = OSError("socket failed")
        with self.assertRaises(OSError):
            source.setRuntimeGain("rf_gain", 45)
        self.assertEqual(source.props["rf_gain"], "auto")
        source.controlSocket = None
        self.assertEqual(source.setRuntimeGain("rf_gain", 45), "pending")
        self.assertEqual(source.props["rf_gain"], 45)

    def test_packet_demand(self):
        from unittest.mock import patch
        from owrx.service import ServiceHandler, Bandplan, SdrClientClass, SdrBusyState
        handler = ServiceHandler.__new__(ServiceHandler)
        handler.running = True
        handler.source = Mock()
        props = {"center_freq": 144640000, "samp_rate": 2500000}
        handler.source.getProps.return_value = props
        handler.source.hasClients.return_value = False
        handler.isSupported = Mock(return_value=True)
        with patch.object(Bandplan, "getSharedInstance") as plan:
            dials = plan.return_value.collectDialFrequencies
            dials.return_value = [{"mode":"packet"}]
            handler._updatePacketDemand()
            dials.assert_called_with((143390000,145890000))
            self.assertEqual(handler.getClientClass(), SdrClientClass.BACKGROUND)
            handler.onBusyStateChange(SdrBusyState.BUSY)
            handler.source.setPacketBackground.assert_called_with(False)
            handler.onBusyStateChange(SdrBusyState.IDLE)
            handler.source.setPacketBackground.assert_called_with(True)
            props["schedule"] = "night"
            handler._updatePacketDemand()
            self.assertEqual(handler.getClientClass(), SdrClientClass.INACTIVE)
            del props["schedule"]
            dials.return_value = []
            handler._updatePacketDemand()
            self.assertEqual(handler.getClientClass(), SdrClientClass.INACTIVE)
            handler.source.setPacketBackground.assert_called_with(False)

    def test_airspy_runtime_gain_connector_commands(self):
        from owrx.source.airspy import AirspySource
        source = AirspySource.__new__(AirspySource)
        source.gainFile = None
        source.savedGain = None
        source.commandMapper = None
        source.advancedConnector = True
        source.modificationLock = threading.RLock()
        source.monitor = object()
        source.controlSocket = Mock()
        source.logger = logging.getLogger("test-airspy")
        source.deviceGainDefaults = PropertyLayer(rf_gain="auto")
        source.runtimeGains = PropertyLayer()
        source.props = PropertyStack()
        source.props.addLayer(2, source.deviceGainDefaults)
        source.props.addLayer(-1, source.runtimeGains)
        source.sdrProps = source.props.filter(*source.getEventNames())
        source.wireEvents()
        source.getRuntimeGainStatus = Mock(return_value={"supported": True, "gain_family": "airspy",
            "agc_supported": True, "gains": {name: {"min": 0, "max": 15, "step": 1}
            for name in ("LNA","MIX","VGA")}})
        self.assertEqual(source.setRuntimeGain("rf_gain", {"LNA": 8, "MIX": 5, "VGA": 10}), "sent")
        source.controlSocket.sendall.assert_called_once_with(b"rf_gain:LNA=8,MIX=5,VGA=10\n")
        self.assertEqual(source.props["rf_gain"], "LNA=8,MIX=5,VGA=10")
        source.profileCarousel = PropertyLayer()
        source.backgroundGains = PropertyLayer()
        source.props.addLayer(-2, source.backgroundGains)
        source.setPacketBackground(True)
        self.assertEqual(source.props["rf_gain"], "auto")
        source.setPacketBackground(False)
        self.assertEqual(source.props["rf_gain"], "LNA=8,MIX=5,VGA=10")
        source.setRuntimeGain("rf_gain", "auto")
        source.controlSocket.sendall.assert_called_with(b"rf_gain:auto\n")
        self.assertEqual(source.deviceGainDefaults["rf_gain"], "auto")
        before = source.controlSocket.sendall.call_count
        with self.assertRaises(ValueError):
            source.setRuntimeGain("rf_gain", {"LNA": 30, "MIX": 1, "VGA": 2})
        self.assertEqual(source.controlSocket.sendall.call_count, before)
        source.controlSocket.sendall.side_effect = OSError("socket failed")
        with self.assertRaises(OSError):
            source.setRuntimeGain("rf_gain", {"LNA": 8, "MIX": 5, "VGA": 10})
        self.assertEqual(source.props["rf_gain"], "auto")

    def test_exact_pre_encoder_pcm_tap(self):
        from csdr.chain.clientaudio import ClientAudioChain
        samples = np.tile(np.array([-25000,32767,-1234,4567],dtype=np.int16),2048)
        for fmt,rate in ((Format.SHORT,12000),(Format.COMPLEX_SHORT,48000)):
            with self.subTest(format=fmt):
                tapped = []
                chain = ClientAudioChain(fmt,rate,rate,"none",False,0,tapped.append)
                output = transfer(chain,fmt,samples,np.int16)
                np.testing.assert_array_equal(output,samples)
                np.testing.assert_array_equal(np.frombuffer(b"".join(tapped),dtype=np.int16),samples)

    def test_same_rate_pcm_passthrough(self):
        # Previously an empty ClientAudioChain silently consumed no samples.
        samples = np.tile(np.array([-32768, 32767, -1234, 4567], dtype=np.int16), 2048)
        for fmt, rate in ((Format.SHORT, 12000), (Format.COMPLEX_SHORT, 48000)):
            with self.subTest(format=fmt):
                chain = ClientAudioChain(fmt, rate, rate, "none", False, 0)
                output = transfer(chain, fmt, samples, np.int16)
                np.testing.assert_array_equal(output, samples)

    def test_hd_stereo_after_mode_switch(self):
        # Match the actual NFM -> HD stereo transition and the 48k rate.
        t = np.arange(8192) / 48000
        samples = np.column_stack((10000*np.sin(2*np.pi*1000*t),
                                   7000*np.sin(2*np.pi*1500*t))).astype(np.int16).ravel()
        for compression in ("none", "adpcm"):
            with self.subTest(compression=compression):
                audio = ClientAudioChain(Format.SHORT, 12000, 12000, compression, False, 0)
                audio.setFormat(Format.COMPLEX_SHORT)
                audio.setInputRate(48000)
                audio.setClientRate(48000)
                # Exercise native external-process pipe -> audio chain.
                chain = Chain([ExecModule(Format.COMPLEX_SHORT, Format.COMPLEX_SHORT, ["cat"]), audio])
                if compression == "none":
                    result = transfer(chain, Format.COMPLEX_SHORT, samples, np.int16)
                    np.testing.assert_array_equal(result, samples)
                else:
                    result = transfer(chain, Format.COMPLEX_SHORT, samples, np.uint8,
                                      output_format=Format.CHAR, output_count=4096)
                    payload = result.tobytes()
                    self.assertTrue(payload.startswith(b"SYNC"))
                    self.assertGreater(len(set(payload[12:])), 8)

    def test_popen_rebind_and_reap(self):
        class Echo(PopenModule):
            def getInputFormat(self): return Format.CHAR
            def getOutputFormat(self): return Format.CHAR
            def getCommand(self): return ["cat"]

        module = Echo()
        source, sink = Buffer(Format.CHAR), Buffer(Format.CHAR)
        reader = source.getReader()
        output = sink.getReader()
        try:
            module.setReader(reader)
            module.setWriter(sink)
            first = module.process
            module.setReader(reader)
            module.setWriter(sink)
            self.assertIs(module.process, first)
            for i in range(3):
                next_sink = Buffer(Format.CHAR)
                next_output = next_sink.getReader()
                previous = module.process
                module.setWriter(next_sink)
                self.assertIsNotNone(previous.poll())
                self.assertIsNot(module.process, previous)
                chunks = []
                def collect():
                    size = 0
                    while size < len(b"decoder-test"):
                        part = next_output.read()
                        if part is None:
                            return
                        chunks.append(bytes(part))
                        size += len(part)
                thread = threading.Thread(target=collect, daemon=True)
                thread.start()
                source.write(b"decoder-test")
                thread.join(3)
                try:
                    self.assertFalse(thread.is_alive())
                    self.assertEqual(b"".join(chunks), b"decoder-test")
                finally:
                    next_output.stop()
                    thread.join(2)
            final = module.process
        finally:
            output.stop()
            module.stop()
        self.assertIsNotNone(final.poll())
        self.assertEqual(module._workers, [])

    def test_exec_argument_vector(self):
        samples = np.arange(4096, dtype=np.int16)
        cmd = [sys.executable, "-c", "import sys; assert sys.argv[1:]==['', 'a b', 'z'*4096]; sys.stdout.buffer.write(sys.stdin.buffer.read(8192)); sys.stdout.buffer.flush()", "", "a b", "z"*4096]
        chain = ExecModule(Format.SHORT, Format.SHORT, cmd)
        result = transfer(chain, Format.SHORT, samples, np.int16)
        np.testing.assert_array_equal(result, samples)

    def test_exec_drains_finite_input_after_pipe_backpressure(self):
        # A child which delays reads fills the pipe. No additional source
        # notification is delivered after transfer writes the only PCM block.
        samples = np.arange(8192, dtype=np.int16)
        script = ("import sys,time; time.sleep(.25); "
                  "data=sys.stdin.buffer.read(16384); "
                  "sys.stdout.buffer.write(data); sys.stdout.buffer.flush()")
        module = ExecModule(Format.SHORT, Format.SHORT, [sys.executable, "-c", script])
        result = transfer(module, Format.SHORT, samples, np.int16)
        np.testing.assert_array_equal(result, samples)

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
