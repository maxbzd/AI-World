"""Install №117 into an already staged, temporary №81+83+89 test tree; no merges.
Usage: python joint.py /clean/checked-out/117 /separate/staged/89
Use the pinned 89 connect.sh first. Never point the second path at the first.
"""
import argparse, shutil, subprocess
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('source',type=Path);p.add_argument('joint',type=Path);a=p.parse_args();src=a.source.resolve();dest=a.joint.resolve()
if src==dest or not(dest/'core/src/social/boundaries/mod.rs').is_file():raise ValueError('need separately prepared tree')
if subprocess.check_output(['git','rev-parse','HEAD'],cwd=dest,text=True).strip()!='34e80b0d2b83758c0cc26cd01c91ae3189a4a01c':raise ValueError('wrong foundation: verify #81/83/89 manifest')
def edit(f,old,new):
 path=dest/f;s=path.read_text()
 if s.count(old)!=1:raise RuntimeError(f+' unexpected anchor '+old[:60])
 path.write_text(s.replace(old,new))
def block(f,begin,end):
 s=(src/f).read_text();x=s.index(begin);return s[x:s.index(end,x)]
def copy(f):
 path=dest/f
 if path.exists():raise FileExistsError(path)
 path.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(src/f,path)
for f in ['core/src/messengers/mod.rs','core/src/messengers/model.rs','core/src/messengers/tests.rs','core/src/messenger_cli.rs']:copy(f)
edit('core/src/lib.rs','pub mod model;','pub mod model;\npub mod messengers;')
ev='core/src/events.rs'
edit(ev,'pub enum Event {','pub enum Event {\n    Messenger117 { record: Box<crate::messengers::model::Record> },')
edit(ev,'Event::God { .. } => "god",','Event::God { .. } => "god",\n            Event::Messenger117 { .. } => "messenger117",')
edit(ev,'| Event::God { .. } => None,','| Event::God { .. } | Event::Messenger117 { .. } => None,')
edit('core/src/world.rs','            Event::WorldCreated { seed, start, home_city, .. } => {','            Event::Messenger117 { record } => crate::messengers::fold(self, record),\n            Event::WorldCreated { seed, start, home_city, .. } => {')
store='core/src/store.rs'
edit(store,'    pub fn meta_get(',block(store,'    pub(crate) fn messenger_tail(','    pub fn meta_get(')+'    pub fn meta_get(')
edit(store,'        self.conn.execute("VACUUM INTO ?1", [out.to_string_lossy().as_ref()])?;','        self.conn.execute("VACUUM INTO ?1", [out.to_string_lossy().as_ref()])?;\n        if self.meta_get("messengers117.world")?.is_some() { crate::messengers::rotate_fork(out)?; }')
sim='core/src/sim.rs'
# Preserve #83 and #89 additions in the very same scheduler and raw HTTP feed.
if 'use anyhow::{Result, bail};' in (dest/sim).read_text():edit(sim,'use anyhow::{Result, bail};','use anyhow::{Context, Result, bail};')
edit(sim,'    pub reading: social::reading::Reading,','    pub reading: social::reading::Reading,\n    messenger_history: crate::messengers::History,\n    messenger_scope: Option<String>,')
edit(sim,'Sim { boundaries89: false','Sim { messenger_history:Default::default(), messenger_scope:None, boundaries89: false')
edit(sim,'        let mut check = saved.then(|| sim.store.saved_replay()).transpose()?;','        let mut check = saved.then(|| sim.store.saved_replay()).transpose()?;\n        let mut private_history=crate::messengers::History::default();')
edit(sim,'            if let Some(check) = &mut check {',block(sim,'            if let Event::Messenger117 { record } = &ev {','            if let Some(check) = &mut check {')+'            if let Some(check) = &mut check {')
needle='        sim.rebuild_queue();\n        Ok(sim)\n    }\n\n    /// Copies the world'
edit(sim,needle,block(sim,'        sim.messenger_history=private_history;','        sim.rebuild_queue();')+needle)
needle='        if weekly {\n            let effects=crate::life::week'
edit(sim,needle,block(sim,'        if weekly && player.is_none() {\n            if let Some(scope)',needle)+needle)
f='server/src/events_db.rs'
edit(f,'        // Keep the cursor moving','        if kind=="messenger117" || payload["type"].as_str()==Some("messenger117"){last=seq;continue;}\n        // Keep the cursor moving')
f='core/src/main.rs'
edit(f,'use aiworld_core::llm','mod messenger_cli;\nuse aiworld_core::llm')
edit(f,'enum Cmd {','enum Cmd {\n    Messenger { #[arg(long)] db: PathBuf, #[command(subcommand)] action: messenger_cli::Command },')
edit(f,'    match Cli::parse().cmd {','    match Cli::parse().cmd {\n        Cmd::Messenger{db,action}=>messenger_cli::run(&db,action)?,')
print('Staged: #81 + official #83/#89 bridges + #117 (not #94, no common acceptance).')

