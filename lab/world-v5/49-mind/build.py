"""Copy source; add a decision port AFTER stock preparation, BEFORE Judge."""

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
ANCHOR = "            crate::initiative_runtime::offline(&self.world, &req.view, t, &mut resp);"
CARD = """
impl Sim {
    pub fn lab49_card(&self) -> Result<(ReflectResponse, String)> {
        let t=self.world.now;
        let req=ReflectRequest{view:self.reflection_view(1,t,WakeReason::Weekly),reason:WakeReason::Weekly};
        let (mut resp,mut source)=self.brain.reflect_with_source(&self.store,&req)?;
        crate::initiative_runtime::offline(&self.world,&req.view,t,&mut resp);
        crate::lab49::choose(&req,&mut resp,&mut source)?;
        Ok((resp,source))
    }
}
"""


def build(out):
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        for part in (
            "Cargo.toml",
            "Cargo.lock",
            "app/Cargo.toml",
            "server/Cargo.toml",
            "lab/study-v1.json",
            "lab/fixtures.json",
            "lab/initiatives/weights.json",
            "lab/idea_diversity/refinements.txt",
            "lab/idea_diversity/methods.txt",
            "lab/idea_diversity/local.txt",
            "data/initiative-needs/needs.jsonl",
            "data/initiative-needs-atlas/needs.jsonl",
            "data/world/kyiv-2019/assets.toml",
        ):
            (base / part).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / part, base / part)
        for part in ("core", "app/src", "server/src"):
            shutil.copytree(
                ROOT / part,
                base / part,
                ignore=shutil.ignore_patterns("target", "*.db*", "UserData"),
            )
        sim = base / "core/src/sim.rs"
        src = sim.read_text(encoding="utf8")
        if src.count(ANCHOR) != 1:
            raise RuntimeError("review the current offline path before running")
        src = src.replace(
            ANCHOR,
            ANCHOR
            + """
            if req.view.age >= 18 && !background {
                crate::lab49::choose(&req,&mut resp,&mut source)?;
            }""",
        )
        sim.write_text(src + CARD, encoding="utf8")
        with (base / "core/src/lib.rs").open("a", encoding="utf8") as lib:
            lib.write("\npub mod lab49;\n")
        shutil.copyfile(HERE / "bridge.rs", base / "core/src/lab49.rs")
        shutil.copyfile(HERE / "engine.rs", base / "core/examples/lab49.rs")
        target = Path(os.environ.get("CARGO_TARGET_DIR", base / "target")).resolve()
        subprocess.run(
            [
                "cargo",
                "build",
                "--config",
                "profile.release.package.aiworld-core.codegen-units=128",
                "--locked",
                "--offline",
                "--release",
                "-p",
                "aiworld-core",
                "--example",
                "lab49",
                "--target-dir",
                target,
            ],
            cwd=base,
            check=True,
        )
        shutil.copyfile(target / "release/examples" / out.name, out)
        out.chmod(0o700)


if __name__ == "__main__":
    import sys

    dest = Path(sys.argv[1])
    dest.mkdir(exist_ok=True, parents=True)
    build(dest / ("lab49.exe" if os.name == "nt" else "lab49"))
