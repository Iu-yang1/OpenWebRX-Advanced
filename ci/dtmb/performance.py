import sys, re
from pathlib import Path
freq, snr, elapsed, tag = sys.argv[1:]
matches = re.findall(r"FEC (\d+) good (\d+) bad", Path(tag+".log").read_text())
good, bad = matches[-1] if matches else ("0", "0")
print(",".join((freq,"2",snr,"0",elapsed,good,bad,str(Path(tag+".ts").stat().st_size))))
