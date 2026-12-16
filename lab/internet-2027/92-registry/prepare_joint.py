"""Optional joint compatibility check; use only inside a new detached checkout as in README."""
from pathlib import Path
from difflib import SequenceMatcher
import subprocess

SOURCE = "b9b9f1ccb9ae88f5c594a1b17d5ad3544eee7c5b"
BASE = "b04196908765215c8391114090dabdac032dd2ef"
REGISTRY = "08eaeddd66839834527dccd2eea32b1770ff1e3b"


def git(*args):
    return subprocess.check_output(["git", *args], text=True)


if (git("rev-parse", "HEAD").strip() != REGISTRY
        or git("branch", "--show-current").strip() or git("status", "--porcelain")
        or git("rev-parse", "--show-prefix").strip()):
    raise SystemExit("Need a clean detached worktree at " + REGISTRY)

# This specific #81 diff only inserts lines. Do not resolve arbitrary conflicts.
for path in git("diff", "--name-only", BASE, SOURCE, "--", "core/src").splitlines():
    p = Path(path)
    new = git("show", f"{SOURCE}:{path}").splitlines(keepends=True)
    if not p.exists():
        if not path.startswith("core/src/social/accounts/"):
            raise ValueError(path)
        p.parent.mkdir(exist_ok=True)
        p.write_text("".join(new), encoding="utf-8")
        continue
    old = git("show", f"{BASE}:{path}").splitlines(keepends=True)
    ours = p.read_text(encoding="utf-8").splitlines(keepends=True)
    blocks = SequenceMatcher(None, old, ours, autojunk=False).get_matching_blocks()
    offsets = {i+k: j+k for i, j, n in blocks for k in range(n)}
    changes = SequenceMatcher(None, old, new, autojunk=False).get_opcodes()
    for op, a, _b, x, y in reversed(changes):
        if op == "equal":
            continue
        if op != "insert":
            raise ValueError(f"unexpected {op} at {path}:{a}")
        here = offsets[a] if a in offsets else offsets[a-1]+1
        ours[here:here] = new[x:y]
    # Keep both revision counters aligned. Never bypass #92's journal_revision.
    p.write_text("".join(ours).replace("Event::SocialV7 { .. } => return,",
                                      "Event::SocialV7 { .. } => {},"), encoding="utf-8")

probe = Path(__file__).with_name("joint81.rs")
Path("core/examples/registry92_joint.rs").write_bytes(probe.read_bytes())
