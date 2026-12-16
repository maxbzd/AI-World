"""Assemble the two pinned PRs in a NEW disposable tree, never in-place."""
from pathlib import Path
import io
import subprocess as sp
import sys
import tarfile

formats = '556107e7084f6d724e47879422b252af8f212c35'
attention = 'b99ff5819f25509c6d4db66ca18753ff99857859'
out = Path(sys.argv[1]).resolve()
out.mkdir()
lab = 'lab/internet-2027/126-live'


def extract(ref, *files):
    blob = sp.check_output(['git', 'archive', ref, '--', *files])
    with tarfile.open(fileobj=io.BytesIO(blob)) as tar:
        tar.extractall(out, filter='data')


def edit(rel, needle, addition, replace=False):
    path = out / 'core/src' / rel
    text = path.read_text()
    assert text.count(needle) == 1, (path, needle)
    path.write_text(text.replace(needle, addition if replace else addition + needle))


extract('HEAD', '.cargo', 'Cargo.lock', 'Cargo.toml', 'app/Cargo.toml', 'app/src',
        'server/Cargo.toml', 'server/src', 'core', 'data/initiative-needs',
        'data/initiative-needs-atlas', 'data/world/kyiv-2019', 'data/world/cities',
        'data/world/start_cities.toml', 'data/world/migration.toml',
        'lab/idea_diversity', 'lab/initiatives/weights.json', 'lab/study-v1.json', lab)
extract(formats, 'viewer/app/formats', 'lab/world-v7-social/84-formats/harness.mjs')
extract(attention, 'core/src/attention', 'core/src/events.rs', 'core/src/judge.rs',
        'core/src/lib.rs', 'core/src/replay.rs', 'core/src/sim.rs', 'core/src/store.rs',
        'core/src/studio.rs', 'core/src/world.rs')

# The following is only glue for the test tree. Keep the real #95 budget,
# inventory, device and cancellation fold unchanged.
edit('lib.rs', 'pub mod attention;', 'pub mod live;\n')
edit('events.rs', '    Attention { record:', '    Live { record: Box<crate::live::Record> },\n')
edit('events.rs', '            Event::Attention { .. } => "attention",',
     '            Event::Live { .. } => "live",\n')
edit('events.rs', '            Event::Attention { record } => Some(record.intent.actor),',
     '            Event::Live { .. } => None,\n')
edit('store.rs', '#[path = "attention/commit.rs"]', '#[path = "live/commit.rs"]\nmod live_commit;\n')
edit('store.rs', 'if (kind == "attention"', 'if (kind=="live" || matches!(event,Event::Live{..}) || kind=="attention"', True)
edit('replay.rs', '            Event::Attention { record } =>',
     '            Event::Live { record } => world.check_live_record(at,seq,record)?,\n')
edit('studio.rs', '        self.world.attention =', '        self.world.live.revision=header_seq;\n')
edit('sim.rs', '            if let Event::Attention { record } = &ev {',
     '            if let Event::Live{record}=&ev {sim.world.check_live_record(t,seq,record)?;}\n')
edit('world.rs', '    pub attention: crate::attention::Timeline,', '    pub live: crate::live::Ledger,\n')
edit('world.rs', '        self.attention.observe(t, ev);',
     '''        if let Event::Live{record}=ev
            && self.check_live_record(t,self.live.revision()+1,record).is_err() {return;}
        if let Event::Attention{record}=ev
            && let Some(slot)=self.attention.interrupted(t,&record.intent) {
            self.live.interrupt(slot.resident_id,t.0);
        }
        self.live.observe(t,ev);
''')
edit('world.rs', '            Event::Attention { .. } => {}', '            Event::Live{..}=>{}\n')
edit('world.rs', '        let original = self.attention.digest(original);',
     '        let original=self.live.digest(original);\n')
edit('attention/projection.rs', '    pub fn revision(&self)', '''
    pub(crate) fn owns_task(&self,world:&str,seq:i64)->bool{
        self.seen.get(world).is_some_and(|keys|keys.values().any(|id|*id==seq))
    }
''')
edit('live/admission.rs', '        match r.command {', '''
        let prepaid = match r.command {
            Start{show} => Some(get(&show)?.end()),
            Watch{minutes,..} | Replay{minutes,..} => Some(t+i64::from(minutes)),
            _=>None
        };
        if let Some(stop)=prepaid
            && !self.attention.last_slot(actor,now).is_some_and(|slot|
                slot.state==crate::attention::State::Active && slot.app_id==r.app_id
                && self.attention.owns_task(&r.world_id,slot.task_ref)
                && slot.activity==crate::attention::Use::Video
                && slot.start_minute==t && slot.start_minute+i64::from(slot.duration_minutes)==stop)
        {return Err(NoAccess)}
''')
edit('live/commit.rs', 'let (reason, cost_minutes) =', 'let (reason, _reserved) =', True)
edit('live/commit.rs', '            cost_minutes,', '            cost_minutes: 0,', True)
test = (out / 'core/tests/live.rs').read_text().split('fn route(')[0]
(out / 'core/tests/live_joint.rs').write_text(test + (out / lab / 'joint.rs').read_text())
print('Temporary core controls assembled at', out)
