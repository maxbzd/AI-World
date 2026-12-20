"""Run only in disposable donor checkouts, never modify the 181 candidate tree."""
from pathlib import Path
import argparse, json, os, subprocess, sys
p=argparse.ArgumentParser();p.add_argument('pin',choices=['93','167']);p.add_argument('checkout',type=Path);p.add_argument('candidate',type=Path);a=p.parse_args()
root=a.checkout.resolve();cand=a.candidate.resolve()
expected={'93':'bbd2eb8b5303f1bf03f07ca97df45d8e76129bd0','167':'ab05e8ee95c6d2c02c36817fbe5a4a7e317ca353'}[a.pin]
assert root!=cand and subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip()==expected
check=(cand/'core/src/bin/storage181-check.rs').read_text().replace('sim.store.dossier_events(', 'sim.store.events_of(')
out=root/'core/src/bin/storage181-check.rs';out.parent.mkdir(parents=True,exist_ok=True)
assert not out.exists();out.write_text(check)
if a.pin=='93':
    out=root/'core/src/history/digital/tests.rs'
    with out.open('a') as f:
        f.write(r'''
#[test]
fn storage181_fixture() {
    let dir=PathBuf::from(std::env::var_os("R6_181_TEMP").unwrap());
    let key=dir.join("gift.json");
    if std::env::var_os("R6_181_REPEAT").is_some() {
        let mut s=Sim::open_saved(&dir.join("restored.db"),pack(),brain()).unwrap();
        let c:Command=serde_json::from_slice(&std::fs::read(key).unwrap()).unwrap();
        let now=s.world.now;let rev=s.world.journal_revision;
        let cash=(s.world.residents[&1].cash_minor,s.world.residents[&2].cash_minor);
        let r=send(&mut s,&c);assert!(r.accepted);
        assert_eq!(s.world.journal_revision,rev);assert_eq!(s.world.now,now);
        assert_eq!((s.world.residents[&1].cash_minor,s.world.residents[&2].cash_minor),cash);
        eprintln!("restored duplicate suppressed, revision={rev} cash={cash:?}");
    } else {
        let mut s=Sim::create(&dir.join("source.db"),pack(),181093,12,brain()).unwrap();
        advance(&mut s,19*60);
        for(k,p)in [("install",install()),("grant",grant()),("gift",transfer())] {
            let c=command(&s,1,k,p);
            let result=send(&mut s,&c);assert!(result.accepted,"{result:?}");
            if k=="gift" { std::fs::write(&key,serde_json::to_vec(&c).unwrap()).unwrap(); }
        }
    }
}
''')
