import json
import os
import subprocess
import sys
with subprocess.Popen(sys.argv[2:]) as p:
    _, status, usage = os.wait4(p.pid, 0)
    p.returncode = os.waitstatus_to_exitcode(status)
    if p.returncode:
        raise SystemExit(p.returncode)
    with open(sys.argv[1], 'x') as f:
        print(json.dumps({"rss_kib": usage.ru_maxrss, "first_seed": int(sys.argv[4]), "last_seed": int(sys.argv[-1])}),file=f)
