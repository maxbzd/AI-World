"""Create a throwaway stack. Never update the current checkout or fetch unpinned refs."""
from pathlib import Path
import json
import subprocess
import sys
import tarfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PINS = json.loads((HERE / "manifest.json").read_text())
BASE = PINS["112"]["base"]


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def extract(out, sha, *paths):
    p = subprocess.Popen(["git", "archive", sha, "--", *paths], cwd=ROOT, stdout=subprocess.PIPE)
    with tarfile.open(fileobj=p.stdout, mode="r|") as tar:
        for member in tar:
            if not member.isfile() and not member.isdir():
                raise ValueError("Not a source file")
            tar.extract(member, path=out, filter="data")
    if p.wait():
        raise RuntimeError(sha)


def build(out):
    out.mkdir(parents=True, exist_ok=False)
    for n in ("108", "109", "112"):
        if PINS[n]["base"] != BASE or git("rev-parse", PINS[n]["sha"] + "^{commit}").decode().strip() != PINS[n]["sha"]:
            raise ValueError("unexpected pin")
    extract(out, BASE, "Cargo.toml", "Cargo.lock", "core/Cargo.toml", "app/Cargo.toml",
            "app/src", "server/Cargo.toml", "server/src", "data/world/kyiv-2019",
            "data/world/migration.toml", "data/world/start_cities.toml", "data/world/cities", "data/taxonomy",
            "data/initiative-needs", "data/initiative-needs-atlas", "lab/idea_diversity",
            "lab/initiatives", "lab/fixtures.json", "lab/study-v1.json", "lab/world-v6/80-social/run.rs")
    extract(out, PINS["112"]["sha"], "core/src")
    extract(out, PINS["108"]["sha"], "core/src/index")
    patch = git("diff", BASE, PINS["108"]["sha"], "--", "core/src/store.rs", "core/src/lib.rs")
    if not patch:
        raise ValueError("no #108 registrations")
    subprocess.run(["git", "apply", "-"], input=patch, cwd=out, check=True)
    extract(out, PINS["109"]["sha"], "viewer/app/search/rank.js", "viewer/app/core/translit.js")
    (out / "core/examples").mkdir()
    (out / "core/examples/knowledge115.rs").write_bytes((HERE / "joint.rs").read_bytes())
    (out / "core/examples/knowledgecheck.rs").write_bytes((ROOT / "core/examples/knowledgecheck.rs").read_bytes())
    (out / "rank.mjs").write_bytes((HERE / "rank.mjs").read_bytes())
    print(out)


if __name__ == "__main__":
    build(Path(sys.argv[1]).resolve())
