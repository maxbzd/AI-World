#!/usr/bin/env python3
"""Read a previously completed same-seed control; continue ONLY inside a new private folder."""
import argparse,json
from pathlib import Path
import endurance as e
def review(controls,output,bins,pack,seed,pop,parts):
    cfg=json.loads((controls/'inputs.json').read_text())
    e.require(len(bins)==len(parts)>=2 and all(d>0 for d in parts) and pop>0,'invalid update steps')
    hashes=[e.hfile(b) for b in bins]
    e.require(len(set(hashes))==len(hashes),'update binaries must differ')
    e.require((cfg['seed'],cfg['founders'],cfg['parts'],cfg['primary_native_sha256'],cfg['update_native_sha256'])==
              (seed,pop,parts,hashes[0],hashes[1:]),'control configuration mismatch')
    e.require(cfg.get('pack_files')==e.pack_manifest(pack),'control pack manifest mismatch')
    output.mkdir(mode=0o700)
    src=controls/'initial.sqlite'; ctrl=controls/'continuous.sqlite'; expected=e.state(ctrl,seed,pop,sum(parts)*1440)
    e.state(src,seed,pop,0)
    states=[];day=0
    for i,(b,d) in enumerate(zip(bins,parts,strict=True)):
        dest=output/f'step-{i}.sqlite';e.copy_db(src,dest);src=dest
        try:
            before=e.state(dest,seed,pop,day*1440);opened=e.native(b,pack,dest,'report','--sample',0)
            e.require(e.state(dest,seed,pop,day*1440)==before,'update reader changed checkpoint')
            if states:e.require(before==states[-1]['after'] and opened==states[-1]['reopened'],'update checkpoint differs')
            t=e.native(b,pack,dest,'run','--days',d,'--parallel',0,'--mind','mock');day+=d
            after=e.state(dest,seed,pop,day*1440);reopened=e.native(b,pack,dest,'report','--sample',0)
            e.require(e.state(dest,seed,pop,day*1440)==after,'update report changed data')
            states.append({'day':day,'exe':e.hfile(b),'before':before,'after':after,'opened':opened,'reopened':reopened,'seconds':t})
        except (ValueError,RuntimeError) as ex:
            e.write(output/'failed.json',{'step':i,'completed_working_days':day,'reason':str(ex),'states':states});raise
    e.require(cfg['pack_files']==e.pack_manifest(pack),'pack changed during update trial')
    e.require(e.state(ctrl,seed,pop,sum(parts)*1440)==expected,'reference changed')
    old=e.native(bins[0],pack,src,'report','--sample',0);orig=e.native(bins[0],pack,ctrl,'report','--sample',0)
    e.require(e.state(ctrl,seed,pop,sum(parts)*1440)==expected,'reference reader changed data')
    e.require(e.state(src,seed,pop,sum(parts)*1440)==after,'rollback reader changed data')
    same=expected==after and orig==reopened==old
    r={'seed':seed,'residents':pop,'days':day,'pack_files':cfg['pack_files'],'steps':states,'baseline_digest':orig,'rollback_digest':old,'same':same}
    e.write(output/'update.json',r);e.require(same,'native upgrade or rollback changed behavior')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--controls',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--binaries',type=Path,nargs='+',required=True);p.add_argument('--pack',type=Path,required=True)
    a=p.parse_args();cfg=json.loads((a.controls/'inputs.json').read_text())
    review(a.controls,a.output,[b.resolve() for b in a.binaries],a.pack.resolve(),cfg['seed'],cfg['founders'],cfg['parts'])
