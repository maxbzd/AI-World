"""Adapt a TEMPORARY checkout containing exact #95 + #176, not the shipped base.
Use: python3 joint95.py /path/to/temporary/checkout. Refuses an unrelated API."""
from pathlib import Path
import argparse,subprocess

SHA="b99ff5819f25509c6d4db66ca18753ff99857859"
ap=argparse.ArgumentParser(description=__doc__);ap.add_argument("temporary",type=Path);root=ap.parse_args().temporary.resolve()
ad="core/src/attention/admission.rs";p=root/ad
authority=subprocess.check_output(["git","-C",str(root),"rev-parse",f"{SHA}:{ad}"],text=True).strip()
if subprocess.check_output(["git","-C",str(root),"hash-object",ad],text=True).strip()!=authority:
    raise SystemExit("Refusing to alter an unaudited or previously adapted #95 admission module")
sim=root/"core/src/sim.rs";s=sim.read_text()
marker="Sim { inclusion_window: None,"
if s.count(marker)!=1: raise SystemExit("Not expected #176 Sim constructor")
# Same admission path that #95 uses; physical attendance cannot occur on ANY journey.
# The computer/call combination rejects drivers and passengers in overlapping trips.
p.write_text(p.read_text()+'''
impl World {
    pub(crate) fn inclusion_external_window(&self, id:u32, t:SimTime, minutes:i64)->bool {
        minutes>0 && self.residents.get(&id).is_some_and(|me|
            self.free(me,Device::Computer,Use::Call,t,t.0.saturating_add(minutes)).is_ok())
    }
}
''')
sim.write_text(s.replace(marker,"Sim { inclusion_window: Some(World::inclusion_external_window),"))
