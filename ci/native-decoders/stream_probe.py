"""Anonymous-pipe smoke tests; silence tests liveness, not RF decode accuracy."""
import ctypes
import fcntl
import os
from pathlib import Path
import select
import subprocess
import tempfile
import time

def probe_stream(command, rate, seconds=4, fifo=None):
    with tempfile.TemporaryDirectory(prefix="decoder-stream-") as tmp:
        env = {**os.environ, "HOME": tmp}
        env.pop("DISPLAY", None)
        meta_fd = None
        if fifo:
            os.mkfifo(Path(tmp) / fifo)
            meta_fd = os.open(Path(tmp) / fifo, os.O_RDONLY | os.O_NONBLOCK)
        with (Path(tmp) / "stderr").open("w+b") as log:
            p = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 stderr=log, env=env, cwd=tmp, start_new_session=True)
            sent = 0
            try:
                fd = p.stdin.fileno()
                out = p.stdout.fileno()
                fcntl.fcntl(fd, fcntl.F_SETPIPE_SZ, 4096)
                capacity = fcntl.fcntl(fd, fcntl.F_GETPIPE_SZ)
                os.set_blocking(fd, False)
                os.set_blocking(out, False)
                start = time.monotonic()
                block = bytes(65536)
                while time.monotonic() - start < seconds:
                    if p.poll() is not None:
                        raise RuntimeError(f"{command[0]} exited early: {p.returncode}")
                    elapsed = time.monotonic() - start
                    try:
                        os.read(out, 65536)
                    except BlockingIOError:
                        pass
                    if meta_fd is not None:
                        try:
                            os.read(meta_fd, 65536)
                        except BlockingIOError:
                            pass
                    if rate:
                        target = int(rate * (elapsed + 0.05))
                        count = min(len(block), max(0, target - sent))
                        count -= count % 8
                        if count:
                            try:
                                sent += os.write(fd, block[:count])
                            except BlockingIOError:
                                pass
                    else:
                        poll = select.poll()
                        poll.register(fd, select.POLLOUT)
                        if any(events & (select.POLLERR | select.POLLHUP | select.POLLNVAL)
                               for _, events in poll.poll(0)):
                            raise RuntimeError(f"{command[0]} closed its input")
                    time.sleep(0.005)
                if rate:
                    assert sent > capacity and sent >= min(rate * seconds // 4, 262144), (command, sent, capacity)
                assert p.poll() is None, command
                print(f"{command[0]}: stream alive, {sent} bytes accepted")
            finally:
                if p.poll() is None:
                    p.kill()
                p.wait(timeout=5)
                p.stdin.close()
                p.stdout.close()
                if meta_fd is not None:
                    os.close(meta_fd)
                log.seek(0)
                print(log.read(16000).decode(errors="replace"))

def probe_nrsc5():
    lib = ctypes.CDLL("libnrsc5.so")
    for symbol in ("nrsc5_open_pipe", "nrsc5_pipe_samples_cs16", "nrsc5_close",
                   "nrsc5_set_callback", "nrsc5_set_mode"):
        getattr(lib, symbol)
    handle = ctypes.c_void_p()
    lib.nrsc5_open_pipe.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
    lib.nrsc5_open_pipe.restype = ctypes.c_int
    assert lib.nrsc5_open_pipe(ctypes.byref(handle)) == 0 and handle.value
    lib.nrsc5_close.argtypes = [ctypes.c_void_p]
    try:
        lib.nrsc5_pipe_samples_cs16.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_int16), ctypes.c_uint]
        lib.nrsc5_pipe_samples_cs16.restype = ctypes.c_int
        data = (ctypes.c_int16 * 16384)()
        for _ in range(16):
            assert lib.nrsc5_pipe_samples_cs16(handle, data, len(data)) == 0
    finally:
        lib.nrsc5_close(handle)

def probe_codecserver():
    """Exercise software AMBE registration, not only the Python import."""
    with tempfile.TemporaryDirectory(prefix="codecserver-") as tmp:
        root = Path(tmp)
        sock = root / "codec.sock"
        config = root / "codecserver.conf"
        config.write_text(f"[server:unixdomainsockets]\nsocket={sock}\n\n[device:softmbe]\ndriver=softmbe\n")
        with (root / "log").open("w+b") as log:
            p = subprocess.Popen(["codecserver", "-c", str(config)],
                                 stdout=log, stderr=subprocess.STDOUT,
                                 stdin=subprocess.DEVNULL, start_new_session=True)
            try:
                deadline = time.monotonic() + 10
                while not sock.is_socket() and time.monotonic() < deadline and p.poll() is None:
                    time.sleep(0.1)
                assert sock.is_socket() and p.poll() is None, "CodecServer did not start"
                subprocess.run(["/usr/bin/python3", "-c",
                    "from digiham.modules import MbeSynthesizer; import sys; assert MbeSynthesizer.hasAmbe(sys.argv[1])",
                    str(sock)], check=True, timeout=10)
                print("Software AMBE provider registered and reachable")
            finally:
                if p.poll() is None:
                    p.kill()
                p.wait(timeout=5)
                log.seek(0)
                print(log.read(16000).decode(errors="replace"))
