"""Register only №151's files on a disposable copy of exact №149. Never modifies an existing checkout accidentally."""
import argparse, shutil, subprocess
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('joint',type=Path);a=p.parse_args()
target=a.joint.resolve(); source=Path(__file__).resolve().parents[3]
assert target!=source
for cmd,want in [(['rev-parse','HEAD'],'cfba6949b104835ec9c3340c4cbfc974f41fdc2c'),(['status','--porcelain'],'')]:
    if subprocess.check_output(['git','-C',target,*cmd],text=True).strip()!=want:raise SystemExit('Need clean exact #149, refusing to change it.')
for src,dst in [('core/src/growth.rs','core/src/growth.rs'),('core/bridges/growth149.rs','core/src/appstores/growth151.rs'),('core/bridges/growth_cli.rs','core/src/bin/aiworld-growth.rs')]:
    f=target/dst
    if f.exists():raise SystemExit('Refusing to overwrite '+str(f))
    shutil.copyfile(source/src,f)
with (target/'core/src/lib.rs').open('a') as f:f.write('\npub mod growth;\n')
with (target/'core/src/appstores/desk.rs').open('a') as f:f.write('\n#[path="growth151.rs"]\npub mod growth151;\n')
