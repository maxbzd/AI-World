"""Map the precise limitation of each assigned atlas row. No broad pass from a proxy."""
import json
from pathlib import Path
from run import BASE,enc
rows=[
('22.1','unimplemented','Close one short street between home and work; verify arrival and legal detour.','core/src/judge.rs; core/src/model.rs::Primitive::Move/Travel','District move, intercity trip and city/district fields exist. No mutable per-road closure in this harness. No routing score.'),
('22.2','inconclusive','Double-list one apartment, relocate a family, verify no double booking or lost ties.','evidence/journal.jsonl','Toggle of person 1 home ownership runs on eight branches; it is not two-platform booking, household migration or a proven no-double-booking guarantee.'),
('22.3','unimplemented','Delivery, contracted ride and concert compete for the same slot.','core/src/model.rs::Primitive::Meet/HostEvent','Activities and travel have durations. No common ride, delivery and ticket inventory wired in this frozen build.'),
('22.4','unrun','Match visible 3D position, building and camera to journal before/after speedup.','evidence/journal.jsonl','Dossier and city/district are observed; no claim about rendered 3D coordinates, camera smoothness or map geometry.'),
('23.1','unrun','Start same city in different eras; distinguish imported future knowledge from independent rediscovery.','data/world/kyiv-2019/world.toml','Only Kyiv-2019 calendar and clocks in this experiment. No dated archive and no independent invention oracle.'),
('23.2','unimplemented','Enact new law after a signed contract; test applicable version and appeal.','core/src/law.rs; core/src/legal.rs','Immigration/legal checks are not a legislative contract versioning and appeal system.'),
('23.3','unimplemented','Residents propose a route to council with a fixed budget; verify actual service and incidence.','core/src/model.rs::Primitive','No council route proposal, municipal appropriation and subsequent route execution in this harness.'),
('23.4','unimplemented','Shrink tax revenue while promised public payments continue; measure arrears and distribution.','core/src/model.rs::GodOp::Stipend','A resident stipend or business tax is not a city budget with balances and payable commitments.'),
('24.1','unimplemented','Cut communications for one day without disabling transit; measure alternate meetings.','core/src/model.rs::Primitive::Message/Meet','Both primitives exist; no independent day-long city communication service outage here.'),
('24.2','inconclusive','Close largest staffed employer on fixed first world, track workers for one week relative to sibling.','evidence/journal.jsonl','Actual owner closure and immediate separation; largest simulated staffed firm chosen by count then id. Not all jobs are modeled firms. Time-to-income, neighbourhood assistance and downstream causal decomposition beyond this scope.'),
('24.3','unimplemented','Isolate water shortage to selected districts, then restore supply.','core/src/model.rs::Primitive','No per-district water stock, exposure and restoration primitive verified.'),
('24.4','unimplemented','Mark part of the city inaccessible, then remove the restriction; trace residents and obligations.','core/src/model.rs::GodOp','MoveCity can move a person; it is not a reversible area closure or a model of displaced households.')]
assert len(set(x[0] for x in rows))==12
def output(path):
    path.write_bytes(b''.join(enc(dict(check_id=i,scope=s,build_sha=BASE,state=st,command="python3 -B audit.py evidence" if st=='inconclusive' else None,
          evidence_ref=ref,owner="223",limitation=l))+b'\n' for i,st,s,ref,l in rows))
if __name__=='__main__':output(Path(__file__).resolve().parent/'coverage.jsonl')
