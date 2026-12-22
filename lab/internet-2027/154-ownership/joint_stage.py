"""Stage pinned, separate native #149 + #150 + #151 with this checkout. No branch is merged.
Aborts on an unknown intersecting edit; never writes to an existing target or source checkout.
Run with git objects for the three pinned commits available from the source clone.
"""
import argparse,difflib,shutil,subprocess
from pathlib import Path
BASE='5f3e190d7498f94ad6a0635a7e2181822f46b224'
STORES='cfba6949b104835ec9c3340c4cbfc974f41fdc2c'
FOUND='0126642822085266357525dc713bcdf193daaa58'
GROW='5aca0b2758dfc9770318776c12a505d63fe6f9f6'
def git(*s):return subprocess.check_output(['git',*map(str,s)],text=True)
def blob(rev,path):return git('show',f'{rev}:{path}')
def changes(rev):return git('diff','--name-only',BASE,rev,'--','core/src','server/src').splitlines()
def edits(a,b):return [(i,j,b[x:y]) for tag,i,j,x,y in difflib.SequenceMatcher(a=a,b=b,autojunk=False).get_opcodes() if tag!='equal']
def weave(base,variants):
 a=base.splitlines(keepends=True);patches=[]
 for s in variants:
  for ch in edits(a,s.splitlines(keepends=True)):
   if ch not in patches:patches.append(ch)
 # Same-anchor additions are independent and retain the order of the pinned components.
 out=[];pos=0
 for i,j,lines in sorted(patches,key=lambda p:(p[0],p[1])):
  if i<pos:raise ValueError(f'overlapping source edits at base line {i+1}')
  out.extend(a[pos:i]);out.extend(lines);pos=j
 return ''.join(out+a[pos:])
def replace(p,a,b,n=1):
 s=p.read_text();assert s.count(a)==n,(p,a,s.count(a),n);p.write_text(s.replace(a,b))
def main():
 p=argparse.ArgumentParser();p.add_argument('target',type=Path);q=p.parse_args();dst=q.target.resolve();assert not dst.exists()
 here=Path(git('rev-parse','--show-toplevel').strip());mine=git('rev-parse','HEAD').strip()
 if git('status','--porcelain','--untracked-files=no').strip():raise SystemExit('Tracked source differs from reported pin. Commit or choose a clean checkout.')
 dst.mkdir(parents=True)
 # Copy only tracked input; do not import other lab runs, local saves or credentials from the checkout.
 paths=['Cargo.toml','Cargo.lock','providers.toml','core','app/Cargo.toml','app/src/main.rs','server/Cargo.toml','server/src','data/initiative-needs','data/initiative-needs-atlas','data/world/kyiv-2019','data/world/cities','data/world/start_cities.toml','data/world/migration.toml','lab/fork_lab','lab/world_sketch','lab/idea_diversity','lab/initiatives','lab/fixtures.json','lab/study-v1.json','lab/internet-2027/154-ownership']
 for name in git('ls-files','-z','--',*paths).split('\0'):
  if not name:continue
  src=here/name;out=dst/name;out.parent.mkdir(parents=True,exist_ok=True)
  if src.is_file():shutil.copy2(src,out)
  else:out.write_bytes(subprocess.check_output(['git','show',f'{mine}:{name}']))
 versions=[STORES,FOUND,mine];changed={v:set(changes(v)) for v in versions}
 for path in sorted(changed[STORES]|changed[FOUND]):
  mm=[v for v in versions if path in changed[v]]
  print(path,flush=True)
  f=dst/path;f.parent.mkdir(parents=True,exist_ok=True)
  if len(mm)==1:f.write_text(blob(mm[0],path));continue
  if path=='core/src/events.rs':
   a=blob(BASE,path);extra=blob(STORES,path);data=blob(mine,path)
   before='| Event::God { .. } => None,';after='| Event::God { .. } | Event::AppstoresV1 { .. } => None,'
   assert extra.count(after)==1 and data.count('| Event::Ownership154 { .. } => None,')==1
   combined=weave(a,[extra.replace(after,before),data])
   f.write_text(combined.replace('| Event::Ownership154 { .. } => None,','| Event::Ownership154 { .. } | Event::AppstoresV1 { .. } => None,'))
  elif path=='core/src/store.rs':
   # Pinned 149 and 154 add checks to exactly the same indexed visit. Preserve both.
   s=weave(blob(BASE,path),[blob(STORES,path),blob(FOUND,path)])
   a='    pub(crate) fn saved_replay(';minefile=blob(mine,path)
   add=minefile.split('    pub(crate) fn has_ownership_receipt',1)[1].split(a,1)[0]
   assert s.count(a)==1
   s=s.replace(a,'    pub(crate) fn has_ownership_receipt'+add+a)
   a='            visit(row.get(2)?, t, ev)?;';assert s.count(a)==1
   f.write_text(s.replace(a,'            if row.get_ref(3)?.as_str()? == "ownership154" || matches!(ev, Event::Ownership154 { .. }) { anyhow::ensure!(ev.kind() == row.get_ref(3)?.as_str()? && ev.subject() == row.get::<_,Option<u32>>(4)?, "ownership index mismatch"); }\n'+a))
  else:f.write_text(weave(blob(BASE,path),[blob(v,path) for v in mm]))
 for a,b in [('core/src/growth.rs','core/src/growth.rs'),('core/bridges/growth149.rs','core/src/appstores/growth151.rs'),('core/bridges/growth_cli.rs','core/src/bin/aiworld-growth.rs')]:
  path=dst/b;assert not path.exists();path.write_text(blob(GROW,a))
 with (dst/'core/src/lib.rs').open('a') as f:f.write('\npub mod growth;\n')
 with (dst/'core/src/appstores/desk.rs').open('a') as f:f.write('\n#[path="growth151.rs"] pub mod growth151;\n')
 # A bound edition keeps its original stable key. Native store remains its only licence authority.
 f=dst/'core/src/appstores/mod.rs'
 replace(f,'        let owner = person(w, r.product.owner)?;', '''        ensure!(w.ownership.source_allows(r.product.owner,r.product.work,r.actor), "service or membership closed");
        let operator=w.ownership.source_operator(r.product.owner,r.product.work);
        let holder=w.ownership.source_recipient(r.product.owner,r.product.work);
        let owner = person(w, r.product.owner)?;''')
 replace(f,'r.actor == owner.id','r.actor == operator',5)
 replace(f,'r.actor != owner.id','r.actor != operator && r.actor != holder',2)
 replace(f,'owner.cash_minor.checked_add(charge).is_some()','person(w,holder)?.cash_minor.checked_add(charge).is_some()')
 f=dst/'core/src/world.rs'
 replace(f,'self.apply_delta(t, r.product.owner, &Delta::Cash { amount: record.paid_minor });','let holder=self.ownership.source_recipient(r.product.owner,r.product.work);self.apply_delta(t, holder, &Delta::Cash { amount: record.paid_minor });')
 replace(f,'vec![record.request.actor, record.request.product.owner]','vec![record.request.actor,self.ownership.source_recipient(record.request.product.owner,record.request.product.work)]')
 # Preserve #150's auxiliary terms validation before allowing an ownership transition on a mixed save.
 f=dst/'core/src/ownership/desk.rs'
 replace(f,'    let mut rev = 0;','    let mut rev = 0; let mut saw_founding=false;')
 replace(f,'            replay.apply(&mut world, seq, t, &e)?;', '            saw_founding |= matches!(&e,Event::Effects{cause,..} if cause==crate::founding::CAUSE);\n            replay.apply(&mut world, seq, t, &e)?;')
 replace(f,'    replay.finish(&mut world)?;','    replay.finish(&mut world)?; crate::founding::validate_if_used(&tx,saw_founding)?;')
 print(dict(base=BASE,stores=STORES,found=FOUND,growth=GROW,ownership=mine),flush=True)
if __name__=='__main__':main()
