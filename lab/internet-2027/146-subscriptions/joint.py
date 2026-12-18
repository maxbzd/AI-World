"""Assemble pinned independent modules in a NEW disposable directory only.
Use clones containing the exact commits. Never merge or alter source branches."""
import argparse,shutil,subprocess,tempfile
from pathlib import Path
P129='e4c1f876f004cacd6711d29ecaca3a41d718e119'
P142='621075a75045b7c4e18a3e5f7737c296ef1c34c4'
BASE='5f3e190d7498f94ad6a0635a7e2181822f46b224'
ROOT=Path(__file__).resolve().parents[3]
def git(repo,*cmd):return subprocess.check_output(['git','-C',str(repo),*cmd])
def show(repo,sha,path):return git(repo,'show',sha+':'+path)
def wire(dst,repo129,repo142):
    for name in ['Cargo.toml','Cargo.lock','core','server','app/Cargo.toml','app/src/main.rs','data/world/kyiv-2019','data/world/start_cities.toml','data/world/migration.toml','data/initiative-needs','data/initiative-needs-atlas','lab/fixtures.json','lab/study-v1.json','lab/initiatives','lab/idea_diversity','lab/world-v6/80-social']:
        src=ROOT/name;out=dst/name;out.parent.mkdir(exist_ok=True,parents=True)
        if src.is_dir():shutil.copytree(src,out,ignore=shutil.ignore_patterns('target','__pycache__'))
        elif src.exists():shutil.copyfile(src,out)
    for repo,pin,dirnames in [(repo129,P129,('core/src/support','core/src/bin/aiworld-support.rs')),(repo142,P142,('core/src/payments','core/src/studio.rs'))]:
        for d in dirnames:
            for f in git(repo,'ls-tree','-r','--name-only',pin,'--',d).decode().splitlines():
                out=dst/f;out.parent.mkdir(exist_ok=True,parents=True);out.write_bytes(show(repo,pin,f))
    def add(path,before,s):
        p=dst/path;t=p.read_text();assert t.count(before)==1,(path,before,t.count(before));p.write_text(t.replace(before,s+before))
    def sub(path,before,after):
        p=dst/path;t=p.read_text();assert t.count(before)==1,(path,before,t.count(before));p.write_text(t.replace(before,after))
    add('core/src/lib.rs','pub mod subscriptions;','pub mod payments;\npub mod support;\n')
    add('core/src/events.rs','    SubscriptionV1 {','    Payment { record: Box<crate::payments::Record> },\n    SupportV1 { record: Box<crate::support::Record> },\n')
    add('core/src/events.rs','            Event::SubscriptionV1 { .. } => "subscription_v1",','            Event::Payment { .. } => "payment",\n            Event::SupportV1 { .. } => "support_v1",\n')
    add('core/src/events.rs','            Event::SubscriptionV1 { .. } => None,','            Event::SupportV1 { .. } | Event::Payment { .. } => None,\n')
    add('core/src/world.rs','    pub(crate) subscriptions:', '    pub journal_revision:i64,\n    pub payments: crate::payments::Index,\n    pub(crate) support:crate::support::Book,\n')
    add('core/src/world.rs','            Event::SubscriptionV1 { record } => {','            Event::SupportV1 { record } => record.apply(self,t),\n            Event::Payment { record } => {if crate::payments::check(self,self.journal_revision+1,t,ev).is_err(){return} crate::payments::apply(self,record);}\n')
    add('core/src/world.rs','        // Peaks of wealth','        self.journal_revision+=1;\n')
    add('core/src/world.rs','        let original = if self.subscriptions.is_empty()', '        let original=if self.support.is_empty(){original}else{mix(original,fnv1a(&serde_json::to_vec(&self.support).unwrap()))};\n        let original=if self.payments.is_empty(){original}else{mix(original,fnv1a(&serde_json::to_vec(&self.payments).unwrap()))};\n')
    add('core/src/replay.rs','            Event::SubscriptionV1 { record } =>','            Event::SupportV1 {record} =>record.check(world,seq,at)?,\n')
    add('core/src/replay.rs','        world.apply(at, ev);','        crate::payments::check(world,seq,at,ev)?;\n')
    add('core/src/sim.rs','            sim.world.apply(t, &ev);','            if let Event::SupportV1{record}=&ev{record.check(&sim.world,seq,t)?;} crate::payments::check(&sim.world,seq,t,&ev)?;\n')
    add('core/src/sim.rs','        if let Some(check) = check {','        crate::payments::verify(sim.store.payment_db(),&sim.world)?;\n')
    add('core/src/store.rs','    pub fn begin(&self)', '    pub(crate) fn payment_db(&self)->&Connection{&self.conn}\n')
    add('core/src/store.rs','            let private = matches!(event, Event::SubscriptionV1','            if matches!(event, Event::Payment{..}|Event::SupportV1{..}) || ["payment","support_v1"].contains(&row.get_ref(3)?.as_str()?){anyhow::ensure!(row.get_ref(3)?.as_str()?==event.kind() && row.get::<_,Option<u32>>(4)?.is_none(),"foreign receipt index");}\n')
    add('core/src/subscriptions/desk.rs','    sr.finish(&mut w)?;', '    crate::payments::verify(db,&w)?;\n')
    # Canonical R6 projections, foreign providers invoked through their own API.
    out=dst/'core/tests/joint146.rs';shutil.copyfile(Path(__file__).with_name('joint.rs'),out)
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--support',type=Path,required=True);a.add_argument('--payments',type=Path,required=True)
    a.add_argument('--prepare',type=Path);opts=a.parse_args()
    if opts.prepare:
        opts.prepare.mkdir(exist_ok=False);wire(opts.prepare,opts.support,opts.payments)
    else:
        with tempfile.TemporaryDirectory(prefix='joint146-') as tmp:
            wire(Path(tmp),opts.support,opts.payments)
            subprocess.run(['cargo','test','--locked','-p','aiworld-core','--test','joint146','--','--nocapture'],check=True,cwd=tmp)

