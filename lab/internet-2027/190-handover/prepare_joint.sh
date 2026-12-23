#!/bin/sh
# Usage: sh prepare_joint.sh /path/to/AI-World /path/to/new/staging-directory /path/to/checked-out-R6-resources
# Git commit objects must be present (links.py --fetch checks the documentation refs).
set -eu
repo=$(cd "$1" && pwd); dest=$2
mkdir "$dest"
dest=$(cd "$dest" && pwd)
base=5f3e190d7498f94ad6a0635a7e2181822f46b224
r182=e14c04a6d0f4ec8eb9f080f958f12e794f6f3afe
r183=bad7be3ec5ed55174cbd7e2286ec150abd3c3457
r187=abe08ec67f32edb9291f67963dee6c5d6295176d
r189=bdc65b87a2c74241db20ad54e925f67d4f83fdc1
python3 - "$repo" "$dest" "$3" "$r187" <<'VERIFY'
import hashlib,pathlib,shutil,subprocess,sys
repo,dest,home=map(pathlib.Path,sys.argv[1:4]); rev=sys.argv[4]
roots=['viewer/app','viewer/index.html','app/ui','data/world/kyiv-2019','data/world/cities','data/world/start_cities.toml','data/world/migration.toml','providers.toml']
trees={}
for field in subprocess.check_output(['git','-C',repo,'ls-tree','-rz',rev,'--',*roots]).split(b'\0'):
    if field:
        meta,path=field.split(b'\t',1);trees[path.decode()]=meta.split()[-1].decode()
if not trees:raise ValueError('no expected resources')
for path,oid in trees.items():
    source=home/path
    if not source.exists(): raise FileNotFoundError(path)
    data=source.read_bytes()
    if hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()!=oid:raise ValueError('wrong resource: '+path)
    new=dest/path;new.parent.mkdir(parents=True,exist_ok=True);new.write_bytes(data)
print('Verified',len(trees),'resources')
VERIFY
git -C "$repo" diff "$base" "$r182" -- viewer/app viewer/index.html > "$dest/182.patch"
git -C "$repo" diff "$base" "$r183" -- viewer/app viewer/index.html > "$dest/183.patch"
(cd "$dest" && git apply --check 182.patch && git apply 182.patch && git apply -C1 --check 183.patch && git apply -C1 183.patch)
git -C "$repo" show "$r189":lab/internet-2027/189-audit/audit.py > "$dest/audit189.py"
printf '%s\n' 'Temporary comparison only. No branches merged.'
