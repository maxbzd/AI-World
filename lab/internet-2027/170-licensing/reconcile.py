"""Resolve known overlaps in the disposable SHA-pinned core assembly; validate every hook once."""
from pathlib import Path
def reconcile(root):
 def replace(path,old,new):
  p=root/path;s=p.read_text();assert s.count(old)==1,(path,old);p.write_text(s.replace(old,new))
 p=root/'core/src/store.rs';s=p.read_text();a=s.index('            let event: Event =',s.index('pub(crate) fn visit_events'));b=s.index('        }\n        Ok(())',a)
 s=s[:a]+'''            let event: Event = serde_json::from_str(payload).context("corrupt event payload")?;
            let kind=row.get_ref(3)?.as_str()?;
            if ["payment","artists_v1","consent167","licensing170"].contains(&kind) || matches!(event,Event::Payment{..}|Event::ArtistsV1{..}|Event::Consent167{..}|Event::Licensing170{..}) {
                anyhow::ensure!(kind==event.kind()&&row.get::<_,Option<i64>>(4)?.is_none(),"protected event header mismatch");
            }
            visit(row.get(2)?,t,event)?;
'''+s[b:];p.write_text(s)
 replace('core/src/sim.rs','record)?;\n            if let Event::ArtistsV1','record)?;\n            }\n            if let Event::ArtistsV1')
 replace('core/src/sim.rs','seq, record)?;\n            if let Event::Consent167','seq, record)?;\n            }\n            if let Event::Consent167')
 p=root/'core/src/events.rs';s=p.read_text()
 for t in ('Consent167','Payment'):s=s.replace(f'Event::{t} {{ .. }} | Event::WorldCreated {{ .. }} | Event::Reseeded {{ .. }} | Event::God {{ .. }} => None,',f'Event::{t} {{ .. }} => None,')
 p.write_text(s)
 p=root/'core/src/replay.rs';s=p.read_text();assert 'crate::payments::check(world, seq, at, ev)?' in s
if __name__=='__main__':
 import sys
 reconcile(Path(sys.argv[1]))
