"""Independent receive-only native observation channel (no physical retune)."""
from threading import Event, Lock
import sys
import socket
from array import array
from owrx.source import SdrSourceEventClient, SdrSourceState, SdrClientClass
from owrx.signal_stream import SignalDescriptor, DIGITAL_VOICE_IF_RATES
from owrx.advanced_dsp import valid_audio, valid_if, valid_agc, valid_sam, DEFAULT_AGC
from owrx.interference_config import valid_interference_config
from pycsdr.modules import Buffer
from pycsdr.types import Format, AgcProfile
from csdr.chain import Chain
from csdr.chain.selector import Selector
from csdr.chain.analog import Am, NFm, Ssb, SAm, WFm, BCFm, select_receiver_agc
from csdr.chain.clientaudio import ClientAudioChain


def build_channel(request, input_rate, center, source_props=None):
    if request.kind == "iq":
        return None
    audio_rate = request.sample_rate
    broadcast = request.kind == "af" and request.mode in ("wfm", "bcfm")
    digital = request.kind == "af" and request.mode in DIGITAL_VOICE_IF_RATES
    rate = 192000 if broadcast else DIGITAL_VOICE_IF_RATES.get(request.mode, audio_rate) if digital else audio_rate
    offset = request.frequency - center
    if rate > input_rate or offset - rate/2 < -input_rate/2 or offset + rate/2 > input_rate/2:
        raise ValueError("Requested channel outside active SDR spectrum; no automatic retune")
    selector = Selector(input_rate, rate, withSquelch=False)
    selector.setFrequencyOffset(offset)
    selector.setBandpass(request.low_cut, request.high_cut)
    config = request.dsp
    from owrx.advanced_dsp import DEFAULT_AFC, valid_afc
    afc = config.get("receive_afc", DEFAULT_AFC)
    if not valid_afc(afc):
        selector.stop()
        raise ValueError("Invalid receive AFC snapshot")
    if request.kind == "af" and not digital:
        selector.setAfc(request.mode, afc)
    if "if_enhancement" in config:
        if not valid_if(config["if_enhancement"]):
            selector.stop()
            raise ValueError("Invalid IF enhancement")
        selector.setEnhancement(config["if_enhancement"])
    legacy = config.get("interference")
    if legacy is not None:
        if not valid_interference_config(legacy):
            selector.stop()
            raise ValueError("Invalid interference snapshot")
        selector.setNoiseBlanker(legacy["nb"], legacy["threshold_db"])
    if request.kind == "if":
        return selector
    nr = config.get("nr_enabled", False)
    threshold = config.get("nr_threshold", 0)
    audio_config = config.get("audio_enhancement")
    if type(nr) is not bool or type(threshold) is not int or not -20 <= threshold <= 20 or (audio_config is not None and not valid_audio(audio_config)):
        selector.stop()
        raise ValueError("Invalid audio enhancement")
    requested = config.get("agc_profile", "")
    custom = config.get("native_agc", DEFAULT_AGC)
    sam = config.get("sam_tracking")
    if requested not in ("", "Off", "Custom", *[p.value for p in AgcProfile]) or not valid_agc(custom) or (sam is not None and not valid_sam(sam)):
        selector.stop()
        raise ValueError("Invalid AGC or SAM snapshot")
    defaults = {"am": AgcProfile.SLOW, "sam": AgcProfile.SLOW,
                "nfm": AgcProfile.SLOW, "usb": AgcProfile.FAST,
                "lsb": AgcProfile.FAST, "cw": AgcProfile.FAST}
    group = "am" if request.mode in ("am", "sam") else "nfm" if request.mode == "nfm" else "ssb"
    profile = defaults.get(request.mode, AgcProfile.SLOW)
    if source_props is not None and group + "_agc_profile" in source_props:
        profile = AgcProfile(source_props[group + "_agc_profile"])
    if digital:
        from csdr.chain.digital_voice import build_digital_voice
        from csdr.chain.demodulator import DemodulatorError, DialFrequencyReceiver
        from owrx.modes import Modes
        mode = Modes.findByModulation(request.mode)
        try:
            if mode is None or not mode.is_available():
                raise ValueError("Digital voice decoder unavailable: " + request.mode)
            codec = source_props["digital_voice_codecserver"] if source_props is not None and "digital_voice_codecserver" in source_props else ""
            demod = build_digital_voice(request.mode, codec)
            if isinstance(demod, DialFrequencyReceiver):
                demod.setDialFrequency(request.frequency)
        except (ValueError, ImportError, OSError, DemodulatorError) as exc:
            selector.stop()
            raise ValueError("Digital voice initialization failed: " + str(exc)) from exc
    elif broadcast:
        tau = source_props["wfm_deemphasis_tau"] if source_props is not None and "wfm_deemphasis_tau" in source_props else 50e-6
        rds = source_props["wfm_rds_rbds"] if source_props is not None and "wfm_rds_rbds" in source_props else False
        demod = (WFm if request.mode == "wfm" else BCFm)(audio_rate, tau, rds)
    elif request.mode == "am":
        demod = Am(profile)
        demod.setSampleRate(rate)
        if sam is not None:
            demod.setCarrierTracking(sam)
    elif request.mode == "sam":
        demod = SAm(rate, profile)
        if sam is not None:
            demod.setCarrierTracking(sam)
    elif request.mode == "nfm":
        demod = NFm(rate, profile)
    else:
        demod = Ssb(profile)
    selected = select_receiver_agc(demod, requested, custom, rate) if not (broadcast or digital) else None
    if not (broadcast or digital) and requested == "Custom" and selected != "Custom":
        selector.stop()
        demod.stop()
        raise ValueError("Custom audio AGC unavailable in native library")
    decoded_rate = demod.getFixedAudioRate() if digital else audio_rate
    audio = ClientAudioChain(demod.getOutputFormat(), decoded_rate, audio_rate, "none", nr, threshold)
    if audio_config is not None:
        audio.setEnhancement(audio_config)
    if legacy is not None:
        audio.setNotches({k: legacy[k] for k in ("auto", "frequencies", "width")})
    return Chain([selector, demod, audio])


class NativeObservation(SdrSourceEventClient):
    def __init__(self, source, request):
        self.source = source
        self.request = request
        self.ready = Event()
        self.cancelled = Event()
        self.lock = Lock()
        self.reader = None
        self.iq_socket = None
        self.chain = None
        self.buffer = None
        self.attached = False
        self.snapshot = None
        self.active = False

    def getClientClass(self):
        return SdrClientClass.BACKGROUND

    def onStateChange(self, state):
        if state == SdrSourceState.RUNNING:
            self.ready.set()
        elif self.active and state in (SdrSourceState.STOPPING, SdrSourceState.TUNING, SdrSourceState.STOPPED):
            self.cancel()

    def onFail(self):
        self.cancel()

    def onShutdown(self):
        self.cancel()

    def onDisable(self):
        self.cancel()

    def source_config(self):
        props = self.source.getProps()
        return int(props["samp_rate"]), int(props["center_freq"]), self.source.getProfileId()

    def open(self, halt, direct_iq=False):
        self.attached = True
        self.source.addClient(self)
        if not self.ready.wait(15) or halt.is_set() or self.cancelled.is_set():
            raise TimeoutError("SDR did not become available")
        self.snapshot = self.source_config()
        rate, center, _ = self.snapshot
        request = self.request
        self.chain = build_channel(request, rate, center, self.source.getProps())
        with self.lock:
            if self.cancelled.is_set():
                raise RuntimeError("Observation cancelled")
            # A connector exposes a dedicated loopback CF32 stream per reader.
            # Give the DTMB subprocess its own fd instead of pumping 80 MB/s
            # through the shared Python reader at 10 MS/s.
            if (direct_iq and self.chain is None and request.kind == "iq" and sys.byteorder == "little"
                    and getattr(self.source, "advancedConnector", False) is True):
                self.iq_socket = socket.create_connection(("127.0.0.1", self.source.getPort()), timeout=3)
                self.iq_socket.setblocking(True)
            elif self.chain is None:
                self.reader = self.source.getBuffer().getReader()
            else:
                self.buffer = Buffer(self.chain.getOutputFormat())
                self.chain.setWriter(self.buffer)
                self.reader = self.buffer.getReader()
                self.chain.setReader(self.source.getBuffer().getReader())
            self.active = True
        return SignalDescriptor(request.kind, "ri16_le" if request.kind == "af" else "cf32_le",
                                rate if request.kind == "iq" else request.sample_rate,
                                center if request.kind == "iq" else request.frequency,
                                request.source_id, request.mode if request.kind == "af" else "",
                                2 if request.kind == "af" and request.mode == "bcfm" else 1)

    def configuration_changed(self):
        return self.cancelled.is_set() or self.source_config() != self.snapshot

    def read(self):
        if self.configuration_changed():
            raise RuntimeError("SDR configuration changed; capture stopped")
        data = self.reader.read()
        if data is None:
            return None
        if self.configuration_changed():
            raise RuntimeError("SDR configuration changed; capture stopped")
        payload = bytes(data)
        if sys.byteorder != "little":
            values = array("h" if self.request.kind == "af" else "f")
            values.frombytes(payload)
            values.byteswap()
            payload = values.tobytes()
        return payload

    def cancel(self):
        self.cancelled.set()
        self.ready.set()
        with self.lock:
            if self.iq_socket is not None:
                try:
                    self.iq_socket.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass  # The connector may already have exited.
                self.iq_socket.close()
                self.iq_socket = None
            if self.reader is not None:
                self.reader.stop()

    def close(self):
        self.cancel()
        if self.chain is not None:
            self.chain.stop()
            self.chain = None
        self.reader = None
        self.buffer = None
        self.active = False
        if self.attached:
            self.attached = False
            self.source.removeClient(self)
