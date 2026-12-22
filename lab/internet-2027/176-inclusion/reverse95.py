"""TEMPORARY #95 adapter: reserve both people after an actual #176 physical meeting."""
from pathlib import Path
import subprocess,sys
root=Path(sys.argv[1]).resolve();path="core/src/attention/projection.rs"
git=lambda *args: subprocess.check_output(["git","-C",str(root),*args],text=True).strip()
if git("hash-object",path)!=git("rev-parse","b99ff5819f25509c6d4db66ca18753ff99857859:"+path):
    raise SystemExit("expected unmodified pinned projection")
f=root/path;s=f.read_text();needle="                    self.block_until(*id, end);"
if s.count(needle)!=1:raise SystemExit("changed native watermark")
s=s.replace("Event::ActionResolved { id, actions, .. } => {","Event::ActionResolved { id, intent, actions } => {")
s=s.replace(needle,needle+'''
                    // The incoming half of an actual in-person meeting uses the same
                    // existing participant watermark, not a second ledger.
                    if intent.starts_with(crate::inclusion::INTENT) && let [a] = actions.as_slice()
                        && a.ok && let crate::model::Primitive::Meet { who, .. } = a.primitive
                        && a.effects.iter().any(|(p,d)| *p==who && matches!(d,Delta::Relation{with,..} if *with==*id))
                        && a.effects.iter().any(|(p,d)| *p==who && matches!(d,Delta::Life{record} if matches!(record.as_ref(),Change::Busy)))
                    {
                        self.block_until(who, end);
                    }
''');f.write_text(s)
lab=Path("lab/internet-2027/176-inclusion")
(root/lab/"reverse95.rs").write_bytes((Path(__file__).parent/"reverse95.rs").read_bytes())
m=root/"core/Cargo.toml";m.write_text(m.read_text()+'\n[[example]]\nname="reverse176"\npath="../lab/internet-2027/176-inclusion/reverse95.rs"\n')
