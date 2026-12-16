"""Apply just the required production adapters in a new disposable checkout."""
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path.cwd()
OUT = Path(sys.argv[1]).resolve()
BASE = '5f3e190d7498f94ad6a0635a7e2181822f46b224'
BROWSER = 'b214a9fb5f1ec740abed75a963c151a5f73c6dc6'
INDEX = 'c2e19bf752a52200379b87626b0de2ed3134493a'
assert (ROOT/'server/src/search/mod.rs').exists()
assert not OUT.is_relative_to(ROOT) and not OUT.exists()
shutil.copytree(ROOT, OUT, ignore=shutil.ignore_patterns('.git', 'target', '__pycache__', 'node_modules'))
for sha, paths in [(BROWSER,['server/src','viewer/app']), (INDEX,['core/src'])]:
    patch = subprocess.check_output(['git','diff','--no-ext-diff','--no-textconv','-U2',BASE,sha,'--',*paths])
    assert patch and b'lab/internet-2027/109-search' not in patch
    subprocess.run(['git','apply','-C1','-'], cwd=OUT, input=patch, check=True)
    print(sha, paths)
shutil.copyfile(Path(__file__).with_name('index108.rs'), OUT/'server/src/search/source.rs')
assert (OUT/'viewer/app/browser/entry.js').is_file()
assert (OUT/'core/src/index/r6.rs').is_file()

(OUT/'server/examples').mkdir(exist_ok=True)
shutil.copyfile(Path(__file__).with_name('index_samples.rs'), OUT/'server/examples/search109.rs')
