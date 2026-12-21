"""Assemble a TEMPORARY, unmerged core at pinned dependency heads; never edit the caller's checkout.
If an ordinary three-way merge conflicts, the caller must examine it (no automatic union).
This is a test utility, not a participant identity mapping between two kinds of club.
"""
from pathlib import Path
import sys, subprocess as sp, shutil, urllib.request, urllib.error, tempfile
BASE='5f3e190d7498f94ad6a0635a7e2181822f46b224'
PINS=[
 ('1a68706d0d41ee8ba38c7e827bc73d12df853784',('core/src/events.rs core/src/lib.rs core/src/local_groups/io.rs core/src/local_groups/mod.rs core/src/main.rs core/src/replay.rs core/src/sim.rs core/src/store.rs core/src/world.rs core/tests/local_groups121.rs').split()),
 ('c4fdcf9d04d0bf9dda007b740647f3973e36ac0d',('core/Cargo.toml core/examples/moderation166.rs core/src/bin/aiworld-moderation.rs core/src/events.rs core/src/lib.rs core/src/moderation/mod.rs core/src/moderation/read.rs core/src/moderation/session.rs core/src/replay.rs core/src/sim.rs core/src/world.rs core/tests/moderation166.rs lab/internet-2027/166-moderation/rig.rs').split())]
out=Path(sys.argv[1]).resolve();out.mkdir(exist_ok=False); root=Path.cwd(); assert (root/'core/src/society/institutions.rs').is_file()
for name in ['core','Cargo.toml','Cargo.lock','app/Cargo.toml','server/Cargo.toml','lab/world-v6/80-social/run.rs','lab/study-v1.json','lab/fixtures.json','lab/initiatives/weights.json','lab/idea_diversity','lab/world_sketch']:
 s=root/name;d=out/name;d.parent.mkdir(exist_ok=True,parents=True)
 if s.is_dir():shutil.copytree(s,d)
 else:shutil.copy(s,d)
for name in ['data','providers.toml']: (out/name).symlink_to(root/name)
for crate in ['app','server']:(out/crate/'src').symlink_to(root/crate/'src',target_is_directory=True)
conflicts=[]
with tempfile.TemporaryDirectory() as temp:
 tmp=Path(temp)
 for sha, files in PINS:
  for name in files:
   d=out/name;d.parent.mkdir(parents=True,exist_ok=True)
   with urllib.request.urlopen('https://raw.githubusercontent.com/maxbzd/AI-World/'+sha+'/'+name,timeout=45) as resp: new=resp.read(3_000_000)
   g=sp.run(['git','show',BASE+':'+name],capture_output=True)
   if not d.exists() or (g.returncode==0 and d.read_bytes()==g.stdout):
    d.write_bytes(new);continue
   if new==d.read_bytes():continue
   assert g.returncode==0, ('new path conflict',name)
   (tmp/'old').write_bytes(g.stdout);(tmp/'new').write_bytes(new)
   p=sp.run(['git','merge-file','-p','-L','current','-L','base','-L',sha,str(d),str(tmp/'old'),str(tmp/'new')],capture_output=True)
   assert p.returncode>=0 and p.returncode<128,name
   d.write_bytes(p.stdout)
   if p.returncode:conflicts.append((sha,name))
print('Pinned temporary source prepared. Conflicts requiring review:',conflicts)

# Manually reviewed, disjoint declarations, match arms and pre-fold validations only.
# Reject any different conflict (including a change in the pinned sides or handling order).
import re, hashlib
expected={'core/src/events.rs': ['41c3631f83059e1b6bc54586b20726d606baf577b7ce38bc85df57524cd0e17c'], 'core/src/replay.rs': ['6395accbf5c6d031c28a9e1050d2d9fb24094298c889003dfcf530a39e73908e'], 'core/src/sim.rs': ['7da5b9260cb2884cf13453474ed4288f2fa46afb214bb61acf9b948a7ecea7af'], 'core/src/world.rs': ['b4d8fbb6ac1f1723650e55b441d3105ed7bd806d29142263511cc09e8d06ac82', 'a058495b4e53655c74fb068631bc1377994fc5cf19fcbcc3bdbdcc3731e8e69d']}
for sha,name in conflicts:
 d=out/name;text=d.read_text();seen=[]
 def resolve(m):
  seen.append(hashlib.sha256(m[0].encode()).hexdigest())
  return m[1]+m[2]
 text=re.sub(r'(?ms)^<<<<<<< current\n(.*?)^=======\n(.*?)^>>>>>>> ([0-9a-f]+)\n',resolve,text)
 assert expected.get(name)==seen,(name,seen)
 d.write_text(text)
assert len(conflicts)==len(expected)
print('Five exact disjoint registration conflicts resolved; no branch merge.')

