import sys, re, json, csv
from pathlib import Path
freq, snr, elapsed, tag, mode = sys.argv[1:]
log = Path(tag+".log").read_text()
rows = [json.loads(s) for s in re.findall(r"^metrics (\[.*\])$", log, re.M)]
backends = set(re.findall(r"^Lock \d+ \| (CPU|GPU) \|", log, re.M))
backend = "+".join(sorted(backends)) or "unknown"
if rows:
    t = rows[-1]
    good, bad, dropped, skipped, packets, loss = t[2],t[3],t[4],t[12],t[13],t[18]
    rate = bad/(good+bad) if good+bad else ""
else:
    good=bad=dropped=skipped=packets=loss=rate=""
csv.writer(sys.stdout).writerow([freq,2,snr,mode,backend,elapsed,good,bad,dropped,skipped,packets,loss,rate,Path(tag+".ts").stat().st_size])
