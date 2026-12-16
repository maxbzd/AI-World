"""Prepare a disposable #98 + #100 + #101 test assembly. Never change the source checkout."""
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[3]
LAB = Path('lab/internet-2027/101-browser')
BASE = '5f3e190d7498f94ad6a0635a7e2181822f46b224'
SHELL = 'b3779cda835413c33c195e8c1937992ba5e9a599'
NAMES = 'adbee3f6a642a713d0453d8220cc146ef2ecaa34'


def git(*args):
    return subprocess.check_output(['git', *args],cwd=ROOT)


def assemble(out):
    assert not out.is_relative_to(ROOT) and not out.exists()
    out.mkdir()

    def put(name, content):
        file = out/name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content)

    def patch(path, before, after):
        file = out/path
        text=file.read_text()
        assert text.count(before)==1, (path,before)
        file.write_text(text.replace(before,after))

    for sha in (SHELL,NAMES):
        assert git('rev-parse',sha+'^{commit}').decode().strip()==sha
    for path in ['app/src','app/ui','server/src','core/src','data/world/kyiv-2019',
                 'data/world/cities','data/initiative-needs','data/initiative-needs-atlas',
                 'viewer/app','viewer/vendor','viewer/menu']:
        shutil.copytree(ROOT/path,out/path)
    for path in ['Cargo.lock','Cargo.toml','core/Cargo.toml','server/Cargo.toml','app/Cargo.toml',
                 'app/build.rs','providers.toml','data/world/migration.toml','data/world/start_cities.toml',
                 'lab/initiatives/weights.json','lab/study-v1.json','lab/fixtures.json',
                 'lab/fork_lab/engine.rs','lab/fork_lab/measures.rs','lab/fork_lab/tests.rs',
                 'lab/idea_diversity/local.txt','lab/idea_diversity/methods.txt',
                 'lab/idea_diversity/refinements.txt','lab/world-v6/80-social/run.rs']:
        put(path,(ROOT/path).read_bytes())
    for file in (ROOT/'viewer').iterdir():
        if file.suffix in ['.js','.css','.html']:
            put(file.relative_to(ROOT),file.read_bytes())

    # Only the pinned Rust core and its event privacy filter; no other PRs or test runners.
    for f in git('diff','--name-only',BASE,NAMES,'--','core/src','server/src/events_db.rs').decode().splitlines():
        put(f,git('show',NAMES+':'+f))
    put('server/src/browser/addresses.rs',(ROOT/LAB/'resolver100.rs').read_bytes())
    put('core/examples/case101.rs',(ROOT/LAB/'case100.rs').read_bytes())

    # Three shared registrations, keeping both features; fail on changed source.
    for f in git('diff','--name-only',BASE,SHELL,'--','viewer').decode().splitlines():
        if f in ['viewer/app/core/router.js','viewer/app/main.js','viewer/app/ui/shell.js']:
            continue
        put(f,git('show',SHELL+':'+f))
    patch('viewer/app/core/router.js',"if (browserEnabled)",
          "import { enabled as internetEnabled } from '../internet/entry.js';\n"
          "if (internetEnabled) PAGES.push('internet');\nif (browserEnabled)")
    patch('viewer/app/main.js',"  browser: () =>", "  internet: () => import('./internet/page.js'),\n  browser: () =>")
    patch('viewer/app/ui/shell.js',"import { route, href }","import { route, href, PAGES }")
    patch('viewer/app/ui/shell.js',"  ...(browserEnabled ?",
          "  ...(PAGES.includes('internet') ? [{id:'internet',label:'Интернет',icon:'world'}] : []),\n  ...(browserEnabled ?")
    # Hand off exactly the already chosen UI profile, not a resident or access grant.
    patch('viewer/app/internet/view.js',"import { esc, nf, nd }",
          "import { enabled as browser101 } from '../browser/entry.js';\nimport { esc, nf, nd }")
    patch('viewer/app/internet/view.js','<div class="n98-tools n98-line">',
          '<div class="n98-tools n98-line">${browser101 ? action("open101","Браузер мира") : ""}')
    patch('viewer/app/internet/page.js',"import { route, setParams }",
          "import { fromShell } from '../browser/entry.js';\nimport { route, go, setParams }")
    patch('viewer/app/internet/page.js',"      case 'home': return visit('home');",
          "      case 'open101': fromShell(scope.id,session.index); return go('browser');\n"
          "      case 'home': return visit('home');")


if __name__=='__main__':
    assemble(Path(sys.argv[1]).resolve())
