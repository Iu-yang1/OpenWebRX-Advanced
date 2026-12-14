from pycsdr.modules import Module as BaseModule
from pycsdr.modules import Reader, Writer, Buffer
from pycsdr.types import Format
from abc import ABCMeta, abstractmethod
from threading import Thread, RLock, Event
from io import BytesIO
from subprocess import Popen, PIPE, TimeoutExpired
import pickle
import logging
import json

logger = logging.getLogger(__name__)


class Module(BaseModule, metaclass=ABCMeta):
    def __init__(self):
        self.reader = None
        self.writer = None
        super().__init__()

    def setReader(self, reader: Reader) -> None:
        self.reader = reader

    def setWriter(self, writer: Writer) -> None:
        self.writer = writer

    def stop(self):
        self.reader = None
        self.writer = None

    @abstractmethod
    def getInputFormat(self) -> Format:
        pass

    @abstractmethod
    def getOutputFormat(self) -> Format:
        pass

    def pump(self, read, write):
        def copy():
            while True:
                data = None
                try:
                    data = read()
                except ValueError:
                    pass
                except BrokenPipeError:
                    break
                if data is None or isinstance(data, bytes) and len(data) == 0:
                    break
                try:
                    write(data)
                except BrokenPipeError:
                    break

        return copy


class AutoStartModule(Module, metaclass=ABCMeta):
    def _checkStart(self) -> None:
        if self.reader is not None and self.writer is not None:
            self.start()

    def setReader(self, reader: Reader) -> None:
        super().setReader(reader)
        self._checkStart()

    def setWriter(self, writer: Writer) -> None:
        super().setWriter(writer)
        self._checkStart()

    @abstractmethod
    def start(self):
        pass


class ThreadModule(AutoStartModule, Thread, metaclass=ABCMeta):
    def __init__(self):
        self.doRun = True
        super().__init__()
        Thread.__init__(self)

    @abstractmethod
    def run(self):
        pass

    def stop(self):
        self.doRun = False
        if self.reader is not None:
            self.reader.stop()
        super().stop()

    def start(self):
        # don't start twice.
        if self.is_alive():
            return
        Thread.start(self)


class PickleModule(ThreadModule):
    def getInputFormat(self) -> Format:
        return Format.CHAR

    def getOutputFormat(self) -> Format:
        return Format.CHAR

    def run(self):
        while self.doRun:
            data = self.reader.read()
            if data is None:
                self.doRun = False
                break
            io = BytesIO(data.tobytes())
            try:
                while True:
                    output = self.process(pickle.load(io))
                    if output is not None:
                        self.writer.write(pickle.dumps(output))
            except EOFError:
                pass

    @abstractmethod
    def process(self, input):
        pass


class LineBasedModule(ThreadModule, metaclass=ABCMeta):
    def __init__(self):
        self.retained = bytes()
        super().__init__()

    def getInputFormat(self) -> Format:
        return Format.CHAR

    def getOutputFormat(self) -> Format:
        return Format.CHAR

    def run(self):
        while self.doRun:
            data = self.reader.read()
            if data is None:
                self.doRun = False
            else:
                self.retained += data
                lines = self.retained.split(b"\n")

                # keep the last line
                # this should either be empty if the last char was \n
                # or an incomplete line if the read returned early
                self.retained = lines[-1]

                # log all completed lines
                for line in lines[0:-1]:
                    parsed = self.process(line)
                    if parsed is not None:
                        self.writer.write(pickle.dumps(parsed))

    @abstractmethod
    def process(self, line: bytes) -> any:
        pass


class JsonParser(LineBasedModule):
    def __init__(self, mode: str):
        self.mode = mode
        super().__init__()

    def process(self, line):
        try:
            msg = json.loads(line)
            if not isinstance(msg, dict):
                return None
            msg["mode"] = self.mode
            return msg
        except json.JSONDecodeError:
            logger.exception("error parsing decoder json")


class PopenModule(AutoStartModule, metaclass=ABCMeta):
    def __init__(self):
        self.process = None
        self._lifecycle = RLock()
        self._halt = Event()
        self._workers = []
        super().__init__()

    @abstractmethod
    def getCommand(self):
        pass

    def _getProcess(self):
        return Popen(self.getCommand(), stdin=PIPE, stdout=PIPE)

    def _prepareProcess(self, process):
        """Write any stream header before launching the input pump."""

    def _extraWorkers(self, process):
        return []

    def setReader(self, reader):
        with self._lifecycle:
            if self.reader is reader:
                return
            self._stopProcess()
            super().setReader(reader)

    def setWriter(self, writer):
        with self._lifecycle:
            if self.writer is writer:
                return
            self._stopProcess()
            super().setWriter(writer)

    def _inputPump(self, process, reader):
        try:
            while not self._halt.is_set():
                data = reader.read()
                if data is None or not len(data):
                    break
                process.stdin.write(bytes(data))
                process.stdin.flush()
        except (BrokenPipeError, OSError, ValueError):
            if not self._halt.is_set() and process.poll() is None:
                logger.debug("decoder input pipe stopped", exc_info=True)
        finally:
            try:
                process.stdin.close()
            except (OSError, ValueError):
                pass

    def _outputPump(self, process, writer):
        # Preserve native sample alignment across arbitrary pipe read boundaries.
        alignment = {Format.CHAR: 1, Format.SHORT: 2, Format.FLOAT: 4,
                     Format.COMPLEX_SHORT: 4, Format.COMPLEX_FLOAT: 8,
                     Format.COMPLEX_CHAR: 2}[self.getOutputFormat()]
        retained = b""
        try:
            while not self._halt.is_set():
                data = process.stdout.read1(4096)
                if not data:
                    break
                data = retained + data
                size = len(data) // alignment * alignment
                retained = data[size:]
                if not size:
                    continue
                while not self._halt.is_set():
                    try:
                        writer.write(data[:size])
                        break
                    except BufferError:
                        self._halt.wait(0.002)
        except (BrokenPipeError, OSError, ValueError):
            if not self._halt.is_set():
                logger.debug("decoder output pipe stopped", exc_info=True)
        finally:
            if retained and not self._halt.is_set():
                logger.warning("decoder exited with a partial output sample")

    def start(self):
        with self._lifecycle:
            if self.reader is None or self.writer is None:
                return
            if self.process is not None:
                if self.process.poll() is None:
                    return
                self._stopProcess()
            process = self._getProcess()
            self.process = process
            try:
                self._prepareProcess(process)
                self.reader.resume()
                self._halt.clear()
                self._workers = [
                    Thread(target=self._inputPump, args=(process, self.reader), name="decoder-input"),
                    Thread(target=self._outputPump, args=(process, self.writer), name="decoder-output"),
                    *self._extraWorkers(process),
                ]
                for worker in self._workers:
                    worker.start()
            except BaseException:
                self._stopProcess()
                raise

    def _stopProcess(self):
        process = self.process
        if process is None:
            return
        self._halt.set()
        if self.reader is not None:
            self.reader.stop()
        if process.poll() is None:
            try:
                process.terminate()
            except ProcessLookupError:
                pass
            try:
                process.wait(3)
            except TimeoutExpired:
                process.kill()
                process.wait()
        else:
            process.wait()
        for worker in self._workers:
            if worker.ident is not None:
                worker.join()
        for stream in (process.stdin, process.stdout, process.stderr):
            if stream is not None:
                stream.close()
        self._workers = []
        self.process = None

    def stop(self):
        with self._lifecycle:
            self._stopProcess()
            super().stop()


class LogReader(Thread):
    def __init__(self, prefix: str, buffer: Buffer):
        self.reader = buffer.getReader()
        self.logger = logging.getLogger(prefix)
        self.retained = bytes()
        super().__init__()
        self.start()

    def run(self) -> None:
        while True:
            data = self.reader.read()
            if data is None:
                return

            self.retained += data
            lines = self.retained.split(b"\n")

            # keep the last line
            # this should either be empty if the last char was \n
            # or an incomplete line if the read returned early
            self.retained = lines[-1]

            # log all completed lines
            for line in lines[0:-1]:
                self.logger.info("{}: {}".format("STDOUT", line.decode(errors="replace")))

    def stop(self):
        if self.reader is not None:
            self.reader.stop()
            self.reader = None
