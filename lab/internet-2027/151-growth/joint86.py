"""Disposable, exact #149 checkout only: extend its #86 compatibility test with real #151 opens."""
from pathlib import Path
import argparse, subprocess, sys
p=argparse.ArgumentParser();p.add_argument('joint',type=Path);a=p.parse_args()
target=a.joint.resolve(); root=Path(__file__).resolve().parents[3]
def git(*k):return subprocess.check_output(['git','-C',target,*k],text=True).strip()
if target==root or git('rev-parse','HEAD')!='cfba6949b104835ec9c3340c4cbfc974f41fdc2c' or git('status','--porcelain'):sys.exit('Need clean exact detached #149')
# Pinned upstream script also requires #97 and #148, exclusively in the disposable copy.
subprocess.run([sys.executable,'lab/internet-2027/149-appstores/stage.py'],cwd=target,check=True)
import shutil
for src,dst in [('core/src/growth.rs','core/src/growth.rs'),('core/bridges/growth149.rs','core/src/appstores/growth151.rs')]:
    assert not (target/dst).exists();shutil.copyfile(root/src,target/dst)
with (target/'core/src/lib.rs').open('a') as f:f.write('\npub mod growth;\n')
with (target/'core/src/appstores/desk.rs').open('a') as f:f.write('\n#[path="growth151.rs"]\npub mod growth151;\n')
f=target/'core/tests/joint149.rs';s=f.read_text()
marker='    let paid = market(p, Resident(2), M::Subscribe)?;'
assert s.count(marker)==1
s=s.replace(marker,'''    use aiworld_core::{growth::Mode,appstores::desk::growth151};
    let refused=growth151::plan(p,&pack()?,2,1000,Mode::Balanced)?;
    assert!(refused["ticket"].is_null());assert_eq!(refused["eligible_offers"],0);
'''+marker)
marker='    let web = cmd(p, 2, z::Intent::OpenWeb {}, 0)?;'
assert s.count(marker)==1
s=s.replace(marker,'''    let candidate=growth151::plan(p,&pack()?,2,1000,Mode::Balanced)?;
    let req:z::Request=serde_json::from_value(candidate["ticket"].clone())?;
    assert_eq!(req.approved_minor,0);
    let out=growth151::apply(p,&pack()?,2,1000,Mode::Balanced,req.clone())?;
    assert_eq!(out["status"],"committed");assert_eq!(out["new_charge_minor"],0);
    assert_eq!(growth151::apply(p,&pack()?,2,1000,Mode::Balanced,req)?["status"],"already_committed");
    assert_eq!(month(&open(p)?),cash-12345);
    assert_eq!(growth151::summary(p,&pack()?)?["products"][0]["active_30d"],1);
'''+marker)
f.write_text(s)
