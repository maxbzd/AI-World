"""Augment #95's unmodified, SHA-pinned local test driver with extra checks; not shipped gameplay."""
import subprocess,sys
from pathlib import Path
root=Path(sys.argv[1]).resolve(); path="lab/internet-2027/95-attention/run.rs"; f=root/path
git=lambda *args:subprocess.check_output(["git","-C",str(root),*args],text=True).strip()
if git("hash-object",path)!=git("rev-parse","b99ff5819f25509c6d4db66ca18753ff99857859:"+path):
    raise SystemExit("expected unaltered local #95 test driver")
s=f.read_text(); mark="                    accepted += 1;"
assert s.count(mark)==1
s=s.replace(mark,'''                    let free=sim.inclusion_window.expect("missing #176 host occupancy adapter");
                    ensure!(!free(&sim.world,PERSON,at,1), "reserved actor was selectable by the physical route");
                    ensure!(!free(&sim.world,PERSON,at.plus_minutes(19),1), "last reserved minute was selectable");
                    if day==0 && i==0 {
                        ensure!(free(&sim.world,PERSON,at.plus_minutes(20),1), "expired reservation still blocked physical use");
                        println!("{}",json!({"inclusion176":{"reserved_seq":reply.event_refs[0],"actor":PERSON,
                            "start_blocked":true,"last_blocked":true,"end_clear":true}}));
                    }
'''+mark)
mark='                    let slot = after.2.unwrap();';assert s.count(mark)==1
s=s.replace(mark,'''                    ensure!(!(sim.inclusion_window.unwrap())(&sim.world,PERSON,at,1),"restoring reopened a protected window");
                    println!("{}",json!({"inclusion176":{"reopened_at":at.0,"occupied_after_reopen":true}}));
'''+mark)
f.write_text(s)
