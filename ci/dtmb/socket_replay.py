"""Require byte-identical TS with a fragmented stream on the decoder's stdin."""
import filecmp
import socket
import subprocess
import sys

with socket.socket() as listener:
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    with socket.create_connection(listener.getsockname(), timeout=30) as feeder, listener.accept()[0] as stream:
        with open("socket.ts", "wb") as output, open(sys.argv[1], "rb") as iq:
            with subprocess.Popen(["./openwebrx-dtmb", "10000000", "8", "4", "0", "0"],
                                  stdin=stream, stdout=output) as decoder:
                while chunk := iq.read(65533):
                    feeder.sendall(chunk)
                feeder.shutdown(socket.SHUT_WR)
                if decoder.wait(timeout=30):
                    raise RuntimeError("socket decoder failed")
if not filecmp.cmp("socket.ts", sys.argv[2], shallow=False):
    raise RuntimeError("socket and file TS differ")
