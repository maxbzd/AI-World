#!/usr/bin/env python3
"""Read a previously completed same-seed control; continue ONLY inside a new private folder."""
import argparse,json
from pathlib import Path
import endurance as e
def review(controls,output,bins,pack,seed,pop,parts):
    cfg=json.loads((controls/'inputs.json').read_text())
    e.require((cfg['seed'],cfg['founders'],cfg['parts'],cfg['primary_native_sha256'],cfg['update_native_sha256'])==
              (seed,pop,parts,e.hfile(bins[0]),[e.hfile(x) for x in bins[1:]]),'control configuration mismatch')
    output.mkdir(mode=0o700)
    src=controls/'initial.sqlite'; ctrl=controls/'continuous.sqlite'; expected=e.state(ctrl,seed,pop,sum(parts)*1440)
    e.state(src,seed,pop,0)
    states=[];day=0
    for i,(b,d) in enumerate(zip(bins,parts,strict=True)):
        dest=output/f'step-{i}.sqlite';e.copy_db(src,dest);src=dest
        try:
            before=e.state(dest,seed,pop,day*1440);opened=e.native(b,pack,dest,'report','--sample',0)
            t=e.native(b,pack,dest,'run','--days',d,'--parallel',0,'--mind','mock');day+=d
            after=e.state(dest,seed,pop,day*1440);reopened=e.native(b,pack,dest,'report','--sample',0)
            states.append({'day':day,'exe':e.hfile(b),'before':before,'after':after,'opened':opened,'reopened':reopened,'seconds':t})
        except (ValueError,RuntimeError) as ex:
            e.write(output/'failed.json',{'step':i,'completed_working_days':day,'reason':str(ex),'states':states});raise
    e.require(e.state(ctrl,seed,pop,sum(parts)*1440)==expected,'reference changed')
    old=e.native(bins[0],pack,src,'report','--sample',0);orig=e.native(bins[0],pack,ctrl,'report','--sample',0)
    same=expected==after and orig==reopened==old
    r={'seed':seed,'residents':pop,'days':day,'steps':states,'baseline_digest':orig,'rollback_digest':old,'same':same}
    e.write(output/'update.json',r);e.require(same,'native upgrade or rollback changed behavior')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--controls',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--binaries',type=Path,nargs='+',required=True);p.add_argument('--pack',type=Path,required=True)
    a=p.parse_args();cfg=json.loads((a.controls/'inputs.json').read_text())
    review(a.controls,a.output,[b.resolve() for b in a.binaries],a.pack.resolve(),cfg['seed'],cfg['founders'],cfg['parts'])
