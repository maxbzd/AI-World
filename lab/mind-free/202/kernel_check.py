"""Local in-process IPython kernel; requires the isolated QA environment, not a server."""
import argparse
import json
import os
from pathlib import Path

import nbformat
from ipykernel.inprocess.manager import InProcessKernelManager

def main():
    p=argparse.ArgumentParser()
    p.add_argument("notebook",type=Path); p.add_argument("output",type=Path)
    p.add_argument("--mode",choices=("smoke","baseline","baseline8","train"),default="smoke")
    p.add_argument("--id",default="example-202")
    a=p.parse_args()
    nb=nbformat.read(a.notebook,4); nbformat.validate(nb)
    os.environ.update(MIND_RUN_ID=a.id,MIND_MODE=a.mode,MIND_OUTPUT_DIR=str(a.output.resolve()))
    km=InProcessKernelManager()
    km.start_kernel()
    try:
        for c in nb.cells:
            if c.cell_type=="code": km.kernel.shell.run_cell(c.source).raise_error()
    finally:km.shutdown_kernel()
    print(json.loads((a.output/"report.json").read_bytes())["state"])

if __name__=="__main__": main()
