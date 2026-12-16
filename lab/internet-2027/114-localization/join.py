"""Create a *separate* worktree. Never modify the checkout being tested."""
import os
from pathlib import Path
import shutil
import subprocess
import sys

BASE = "5f3e190d7498f94ad6a0635a7e2181822f46b224"
CATALOG = "185d2e669735f689c3be99d30d9b14a8d69ce14c"
INDEX = "c2e19bf752a52200379b87626b0de2ed3134493a"
dest = Path(sys.argv[1]).absolute()
if dest.exists() or dest.is_relative_to(Path.cwd()):
    raise SystemExit("Use a fresh sibling directory")
env = {**os.environ, "GIT_OPTIONAL_LOCKS":"0"}
def git(*args):
    return subprocess.check_output(["git", *args],env=env)
for sha in [BASE,CATALOG,INDEX]:
    assert git("cat-file","-t",sha).strip()==b"commit"
git("worktree","add","--detach",str(dest),"HEAD")

def apply(sha,*paths):
    patch = git("diff","--binary",BASE,sha,"--",*paths)
    assert patch
    subprocess.run(["git","apply","--whitespace=nowarn"],input=patch,check=True,cwd=dest)

apply(CATALOG,"core/src/catalog","core/src/lib.rs","core/src/store.rs")
apply(INDEX,"core/src/index","core/src/lib.rs")
# Store uses the same insertion point in 108 and 114. Retain both declarations.
decl = '#[path = "index/r6_store.rs"]\nmod index108;'
assert decl in git("show",f"{INDEX}:core/src/store.rs").decode()
path = dest/"core/src/store.rs"
text = path.read_text()
anchor = '#[path = "localization/guard.rs"]'
assert text.count(anchor)==1
path.write_text(text.replace(anchor,decl+"\n\n"+anchor))
shutil.copyfile(dest/"lab/internet-2027/114-localization/joint.rs",dest/"core/examples/joint114.rs")
subprocess.run(["git","diff","--check"],check=True,cwd=dest)
