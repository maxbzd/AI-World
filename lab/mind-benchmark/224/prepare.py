"""Extract minimum input files from five separate local Git snapshots, no merges/network."""
from balance import *
import sys
def main(repo,out):
    out.mkdir(exist_ok=False)
    for n,c in load(ROOT/'pins.json').items():
        for path,h in c['files'].items():
            b=subprocess.run(['git','-C',str(repo),'show',c['ref']+':lab/mind-benchmark/'+n+'/'+path],check=True,capture_output=True).stdout
            need(blob(b)==h,'wrong blob');loc=out/n/path;loc.parent.mkdir(parents=True,exist_ok=True);loc.write_bytes(b)
    verify_inputs(out)
if __name__=='__main__':main(*map(Path,sys.argv[1:]))

