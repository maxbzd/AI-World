"""Resolve the exact overlapping replay hooks in a disposable #96/#105/#153/#167 build."""
from pathlib import Path
def reconcile():
    p=Path('core/src/sim.rs');s=p.read_text()
    start=s.index('            if let Event::Consent167',s.index('sim.store.visit_events('));end=s.index('            if let Event::ActionResolved',start)
    s=s[:start]+'''            match &ev {
                Event::Consent167 { record } => crate::consent167::validate_replay(&sim.world,record,t)?,
                Event::Library { record } => record.check(&sim.world,seq,t)?,
                Event::ServiceTransferV1 { record } => crate::services::check(&sim.world,seq,t,record)?,
                _ => {}
            }
'''+s[end:];p.write_text(s)
    p=Path('core/src/store.rs');s=p.read_text();start=s.index('        let mut st = ',s.index('pub(crate) fn visit_events('));end=s.index('        Ok(())',start)
    s=s[:start]+'''        let mut st=self.conn.prepare("SELECT t,payload,seq,kind,subject FROM events ORDER BY seq")?;
        let mut rows=st.query([])?;
        while let Some(r)=rows.next()? {
            let ev:Event=serde_json::from_str(r.get_ref(1)?.as_str()?)?;
            let k=r.get_ref(3)?.as_str()?;
            if matches!(k,"consent167"|"library"|"service_transfer_v1") || matches!(ev,Event::Consent167{..}|Event::Library{..}|Event::ServiceTransferV1{..}) {
                anyhow::ensure!(ev.kind()==k && r.get::<_,Option<i64>>(4)?.is_none(),"joint header mismatch");
            }
            visit(r.get(2)?,SimTime(r.get(0)?),ev)?;
        }
'''+s[end:];p.write_text(s)
    p=Path('core/src/events.rs');s=p.read_text().replace('Event::ServiceTransferV1 { .. } | Event::WorldCreated { .. } | Event::Reseeded { .. } | Event::God { .. } => None,','Event::ServiceTransferV1 { .. } => None,');p.write_text(s)
if __name__=='__main__':reconcile()
