from csdr.chain import Chain
from csdr.module import Module
import threading
import logging
from pycsdr.modules import AudioResampler, Convert, AdpcmEncoder, Limit, NoiseFilter
from pycsdr.types import Format
from owrx.advanced_dsp import DEFAULT_AUDIO, audio_enabled


def isStereo(format: Format):
    return format == Format.COMPLEX_FLOAT or format == Format.COMPLEX_SHORT


class PcmPassthrough(Module):
    """Bit-exact PCM relay for the no-conversion path.

    Chain has no implicit forwarding when it contains zero workers. Keep an
    actual worker when rates and formats already match, including raw HD PCM.
    """
    def __init__(self, format: Format, tap=None):
        super().__init__()
        self.format = format
        self.tap = tap
        self.lifecycle = threading.RLock()
        self.halt = threading.Event()
        self.worker = None

    def getInputFormat(self):
        return self.format

    def getOutputFormat(self):
        return self.format

    def _stopWorker(self):
        if self.worker is not None:
            self.halt.set()
            self.reader.stop()
            self.worker.join()
            self.worker = None

    def _startWorker(self):
        if self.reader is not None and self.writer is not None:
            self.reader.resume()
            self.halt.clear()
            self.worker = threading.Thread(
                target=self._copy, args=(self.reader, self.writer),
                name="pcm_passthrough")
            self.worker.start()

    def setReader(self, reader):
        with self.lifecycle:
            if self.reader is reader:
                return
            self._stopWorker()
            super().setReader(reader)
            self._startWorker()

    def setWriter(self, writer):
        with self.lifecycle:
            if self.writer is writer:
                return
            self._stopWorker()
            super().setWriter(writer)
            self._startWorker()

    def stop(self):
        with self.lifecycle:
            self._stopWorker()
            super().stop()

    def _copy(self, reader, writer):
        while not self.halt.is_set():
            try:
                data = reader.read()
                if data is None or not len(data):
                    return
                # PyCSDR's writer accepts bytes, and read() exposes a ring
                # buffer view. Copy before waiting for downstream capacity.
                data = bytes(data)
                for offset in range(0, len(data), 4096):
                    block = data[offset:offset+4096]
                    while not self.halt.is_set():
                        try:
                            writer.write(block)
                            if self.tap is not None:
                                self.tap(block)
                            break
                        except BufferError:
                            self.halt.wait(0.002)
            except (BrokenPipeError, ValueError):
                if not self.halt.is_set():
                    logging.getLogger(__name__).exception("PCM passthrough stopped")
                return


class Converter(Chain):
    def __init__(self, format: Format, inputRate: int, clientRate: int, nrEnabled: bool, nrThreshold: int, notches=None, enhancement=None, pcmTap=None):
        workers = []
        self.nr = None
        self.notches = None
        self.enhancement = None
        enhanced = bool(enhancement and audio_enabled(enhancement))
        notch_enabled = bool(notches and (notches['auto'] or notches['frequencies']))
        if isStereo(format):
            # we only have an audio resampler for complex float ATM,
            # so if we need to resample, we need to convert
            if (inputRate != clientRate or enhanced or notch_enabled) and format != Format.COMPLEX_FLOAT:
                workers += [Convert(format, Format.COMPLEX_FLOAT)]
            if notch_enabled:
                from csdr.module.interference import StereoNotchModule
                self.notches = StereoNotchModule(inputRate, notches)
                workers.append(self.notches)
            if enhanced:
                from csdr.module.interference import EnhancementModule
                self.enhancement = EnhancementModule(Format.COMPLEX_FLOAT, inputRate, enhancement, "audio")
                workers.append(self.enhancement)
            if inputRate != clientRate:
                workers += [
                    AudioResampler(Format.COMPLEX_FLOAT, inputRate, clientRate),
                    Limit(Format.COMPLEX_FLOAT),
                    Convert(Format.COMPLEX_FLOAT, Format.COMPLEX_SHORT)
                ]
            elif format != Format.COMPLEX_SHORT or enhanced or notch_enabled:
                if enhanced:
                    workers.append(Limit(Format.COMPLEX_FLOAT))
                workers += [Convert(Format.COMPLEX_FLOAT if enhanced or notch_enabled else format, Format.COMPLEX_SHORT)]
        else:
            # we only have an audio resampler and noise filter for float ATM,
            # so if we need to resample or remove noise, we need to convert
            if (inputRate != clientRate or nrEnabled or notch_enabled or enhanced) and format != Format.FLOAT:
                workers += [Convert(format, Format.FLOAT)]
            if notch_enabled:
                from csdr.module.interference import InterferenceModule
                self.notches = InterferenceModule(Format.FLOAT, inputRate, notches)
                workers += [self.notches]
            if nrEnabled:
                self.nr = NoiseFilter(nrThreshold)
                workers += [ self.nr ]
            if enhanced:
                from csdr.module.interference import EnhancementModule
                self.enhancement = EnhancementModule(Format.FLOAT, inputRate, enhancement, "audio")
                workers.append(self.enhancement)
            if inputRate != clientRate:
                workers += [
                    AudioResampler(Format.FLOAT, inputRate, clientRate),
                    Limit(Format.FLOAT),
                    Convert(Format.FLOAT, Format.SHORT)
                ]
            elif format != Format.SHORT or nrEnabled or notch_enabled or enhanced:
                # Optional audio DSP runs in float even for same-rate int16 input.
                if enhanced:
                    workers.append(Limit(Format.FLOAT))
                workers += [Convert(Format.FLOAT if nrEnabled or notch_enabled or enhanced else format, Format.SHORT)]
        if pcmTap is not None:
            workers.append(PcmPassthrough(Format.COMPLEX_SHORT if isStereo(format) else Format.SHORT, pcmTap))
        elif not workers:
            workers.append(PcmPassthrough(format))
        super().__init__(workers)

    def setNrThreshold(self, nrThreshold: int) -> None:
        if self.nr is not None:
            self.nr.setThreshold(nrThreshold)


class ClientAudioChain(Chain):
    def __init__(self, format: Format, inputRate: int, clientRate: int, compression: str, nrEnabled: bool, nrThreshold: int, pcmTap=None):
        self.format = format
        self.inputRate = inputRate
        self.clientRate = clientRate
        self.nrEnabled = nrEnabled
        self.nrThreshold = nrThreshold
        self.pcmTap = pcmTap
        self.notchConfig = {"frequencies": [], "auto": False, "width": 50}
        self.enhancementConfig = dict(DEFAULT_AUDIO)
        workers = []
        self.converter = self._buildConverter()
        if not self.converter.empty():
            workers += [self.converter]
        if compression == "adpcm":
            workers += [self._buildEncoder()]
        super().__init__(workers)

    def _buildConverter(self):
        return Converter(self.format, self.inputRate, self.clientRate, self.nrEnabled, self.nrThreshold,
                         self.notchConfig, self.enhancementConfig, self.pcmTap)

    def _buildEncoder(self):
        format = Format.COMPLEX_SHORT if isStereo(self.format) else Format.SHORT
        return AdpcmEncoder(format, sync=True)

    def _updateConverter(self):
        self.converter = self._buildConverter()
        index = self.indexOf(lambda x: isinstance(x, Converter))
        if self.converter.empty():
            if index >= 0:
                self.remove(index)
        else:
            if index >= 0:
                self.replace(index, self.converter)
            else:
                self.insert(0, self.converter)

    def getOutputFormat(self) -> Format:
        # if our audio chain happens to be empty,
        # just return assumed audio output format
        if not self.empty():
            return super().getOutputFormat()
        elif isStereo(self.format):
            return Format.COMPLEX_SHORT
        else:
            return Format.SHORT

    def setFormat(self, format: Format) -> None:
        if format == self.format:
            return
        adpcmIndex = -1
        if isStereo(format) != isStereo(self.format):
            # is it safe to remove reader and writer here?
            # hopefully they get reattached in dsp.py
            self.writer = None
            self.reader = None
            # will have to recreate encoder later
            adpcmIndex = self.indexOf(lambda x: isinstance(x, AdpcmEncoder))
            if adpcmIndex >= 0:
                self.remove(adpcmIndex)
        self.format = format
        self._updateConverter()
        # recreate encoder if needed
        if adpcmIndex >= 0:
            self.append(self._buildEncoder())

    def setInputRate(self, inputRate: int) -> None:
        if inputRate == self.inputRate:
            return
        self.inputRate = inputRate
        self._updateConverter()

    def setClientRate(self, clientRate: int) -> None:
        if clientRate == self.clientRate:
            return
        self.clientRate = clientRate
        self._updateConverter()

    def setAudioCompression(self, compression: str) -> None:
        index = self.indexOf(lambda x: isinstance(x, AdpcmEncoder))
        if compression == "adpcm":
            if index < 0:
                self.append(self._buildEncoder())
        else:
            if index >= 0:
                self.remove(index)

    def setEnhancement(self, config):
        if config == self.enhancementConfig:
            return
        self.enhancementConfig = config
        enabled = audio_enabled(config)
        if self.converter.enhancement is not None and enabled:
            self.converter.enhancement.configure(config)
        elif enabled != (self.converter.enhancement is not None):
            self._updateConverter()

    def setNotches(self, config):
        if config == self.notchConfig:
            return
        self.notchConfig = config
        enabled = bool(config['auto'] or config['frequencies'])
        if self.converter.notches is not None and enabled:
            self.converter.notches.configure(config)
        elif enabled != (self.converter.notches is not None):
            self._updateConverter()

    def setNrEnabled(self, nrEnabled: bool) -> None:
        if nrEnabled == self.nrEnabled:
            return
        self.nrEnabled = nrEnabled
        self._updateConverter()

    def setNrThreshold(self, nrThreshold: int) -> None:
        self.nrThreshold = nrThreshold
        if self.converter is not None:
            self.converter.setNrThreshold(nrThreshold)
