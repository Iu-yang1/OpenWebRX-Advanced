from pycsdr.modules import ExecModule
from pycsdr.types import Format

import os
from csdr.satdump import live_command


class SatDumpModule(ExecModule):
    def __init__(self, mode: str = "noaa_apt", sampleRate: int = 50000, frequency: int = 137100000, outFolder: str = "/tmp/satdump", options = None):
        # Make sure we have output folder
        try:
            os.makedirs(outFolder, exist_ok = True)
        except:
            outFolder = "/tmp"
        # Keep the live CADU/product behaviour defined by SatDump's pipeline.
        cmd = live_command(mode, sampleRate, frequency, outFolder, options)
        # Create parent object
        super().__init__(Format.COMPLEX_FLOAT, Format.CHAR, cmd, doNotKill=True)
