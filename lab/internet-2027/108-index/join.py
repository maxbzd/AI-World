"""Build only a disposable copy; do not merge or edit any checkout."""
from pathlib import Path
import os
import shutil
import subprocess as sp
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BASE = "5f3e190d7498f94ad6a0635a7e2181822f46b224"
REG = "ffd1e4fff2e7849c6f606fe2f1fa59bc06268d8e"
ADDR = "adbee3f6a642a713d0453d8220cc146ef2ecaa34"
POLICY = "cecf59ed282840a0f1580a3e5c0981c8fc394854"


def git(*args):
    return sp.check_output(["git", *args], cwd=ROOT)


def build(out):
    if out.exists() or out.is_relative_to(ROOT):
        raise ValueError("Pass a NEW path outside your checkout")
    for ref in [BASE, REG, ADDR, POLICY]:
        if git("rev-parse", ref + "^{commit}").decode().strip() != ref:
            raise ValueError(ref)
    paths = [
        "Cargo.lock", "Cargo.toml", "app/Cargo.toml", "server/Cargo.toml",
        "app/src", "server/src", "core", "data/world/kyiv-2019", "data/world/cities",
        "data/world/migration.toml", "data/world/start_cities.toml",
        "data/initiative-needs", "data/initiative-needs-atlas", "lab/study-v1.json",
        "lab/fixtures.json", "lab/initiatives/weights.json", "lab/idea_diversity/refinements.txt",
        "lab/idea_diversity/methods.txt", "lab/idea_diversity/local.txt",
        "lab/internet-2027/100-addresses",
    ]
    with tempfile.TemporaryDirectory() as tmp:
        sp.run(["tar", "-xf", "-"], input=git("archive", ADDR, "--", *paths), cwd=tmp, check=True)
        env = dict(os.environ, GIT_DIR=git("rev-parse", "--absolute-git-dir").decode().strip())
        sp.run([sys.executable, "lab/internet-2027/100-addresses/prepare_joint.py", out],
               cwd=tmp, check=True, env=env)
    # Separate registration commits apply to different lines; no hand edits.
    for ref in (POLICY, "HEAD"):
        patch = git("diff", "--binary", BASE, ref, "--", "core/src")
        sp.run(["git", "apply", "-"], input=patch, cwd=out, check=True)
    shutil.copyfile(HERE / "joint.rs", out / "core/examples/joint108.rs")
    shutil.copytree(HERE, out / HERE.relative_to(ROOT))
    print("Index", git("rev-parse", "HEAD").decode().strip(), "with", POLICY, ADDR, REG)


if __name__ == "__main__":
    build(Path(sys.argv[1]).resolve())
