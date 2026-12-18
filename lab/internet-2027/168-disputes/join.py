"""Compose pinned production sources in a DISPOSABLE empty target, never in the real branch.
The shared store visitor has one combined header check; disagreements elsewhere stop the build.
Usage: python join.py CLEAN_SOURCE EMPTY_DIR, from the candidate. Fetch the three pinned commits first.
"""
import difflib,os,pathlib,shutil,subprocess,sys
src,target=map(lambda x:pathlib.Path(x).resolve(),sys.argv[1:]);assert src!=target and not target.exists()
base='5f3e190d7498f94ad6a0635a7e2181822f46b224'
pins=['0a1951e91063fcd0a099b30a9560766257c3b351','b0735e5e93ce7596d05888a158b73c5e2958e114','c4fdcf9d04d0bf9dda007b740647f3973e36ac0d']
def git(*a,check=True):
 v=subprocess.run(['git','-C',src,*a],capture_output=True,check=check)
 return v.stdout.decode() if not v.returncode else ''
# Only required checkout copies, never .git, compiled files or test worlds.
target.mkdir(); 
for name in ['Cargo.toml','Cargo.lock','core','server','app/src','app/Cargo.toml','data','lab/study-v1.json','lab/idea_diversity','lab/initiatives','lab/world-v6/80-social','lab/internet-2027/168-disputes']:
 p=src/name;q=target/name;q.parent.mkdir(parents=True,exist_ok=True)
 if p.is_dir():shutil.copytree(p,q,ignore=shutil.ignore_patterns('__pycache__','target'))
 else: shutil.copyfile(p,q)
changed={}
for sha in pins:
 for f in git('diff','--name-only',base,sha,'--','core/src','server/src').splitlines():
  changed.setdefault(f,[]).append(sha)
def edits(old,new):
 return [(i,j,new[k:l]) for tag,i,j,k,l in difflib.SequenceMatcher(None,old,new,autojunk=False).get_opcodes() if tag!='equal']
for f,branches in changed.items():
 dest=target/f;original=git('show',base+':'+f,check=False)
 ours=dest.read_text() if dest.exists() else original
 variants=[ours]+[git('show',s+':'+f) for s in branches]
 if not original:
  distinct={s for s in variants if s};assert len(distinct)==1,f;dest.parent.mkdir(exist_ok=True,parents=True);dest.write_text(distinct.pop());continue
 if f=='core/src/store.rs':
  # Use #144 real typed store implementation including its header count, then union guards.
  final=git('show',pins[1]+':'+f);pat='    pub(crate) fn reputation_db'
  final=final.replace(pat,'    pub(crate) fn sources_db(&self) -> &Connection { &self.conn }\n'+pat)
  pat='            visit(row.get(2)?, t, ev)?;';assert final.count(pat)==1
  final=final.replace(pat,'''            if crate::sources::receipt(&ev).is_some() || ev.kind()=="dispute" || row.get_ref(3)?.as_str()?=="dispute" || matches!(&ev,Event::ActionResolved{actions,..} if actions.iter().any(|a| a.effects.iter().any(|(_,d)|matches!(d,crate::model::Delta::Sale{..})))) {
                anyhow::ensure!(row.get_ref(3)?.as_str()?==ev.kind() && row.get::<_,Option<u32>>(4)?==ev.subject(),"wrong index");
            }
'''+pat);dest.write_text(final);continue
 old=original.splitlines(True); by={}
 for s in variants:
  for i,j,ss in edits(old,s.splitlines(True)):
   if (i,j) not in by:by[i,j]=ss
   elif by[i,j]!=ss:
    if i!=j:raise ValueError((f,i,j,by[i,j],ss))
    by[i,j]+=ss
 last=len(old);out=old.copy()
 for (i,j),ss in sorted(by.items(),reverse=True):
  if j>last:raise ValueError(('overlap',f,i,j,last))
  out[i:j]=ss;last=i
 dest.write_text(''.join(out))
print('pinned modules:',*pins)

