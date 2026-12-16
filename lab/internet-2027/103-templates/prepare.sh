#!/bin/sh
# Only in a disposable, clean checkout of #103. No changes to the source branch.
set -eu
base=5f3e190d7498f94ad6a0635a7e2181822f46b224
dep=1dcf61eedc342431489bbd8a74a573050c7deeef
lab=lab/internet-2027/103-templates
test -z "$(git status --porcelain)"
git cat-file -e "$dep^{commit}"
git diff -U1 "$base" "$dep" -- core/src server/src viewer ':!server/src/lib.rs' | git apply -C1
# The two opt-in feature flags attach at the same line. Keep both exactly once.
python3 - "$dep" <<'PY'
from pathlib import Path
from subprocess import check_output
import sys
p=Path("server/src/lib.rs")
s=p.read_text()
deps=check_output(["git","show",sys.argv[1]+":"+str(p)]).decode().splitlines()
for marker,fragment in [('mod templates;', 'mod builder;'),
                        ('        if self.world_id.is_some() && templates::enabled()', 'builder::enabled()'),
                        ('        .route("/api/templates"', '.route("/api/builder')]:
    lines=[line for line in deps if fragment in line]
    assert len(lines)==(2 if fragment.startswith(".route") else 1) and s.count(marker)==1
    s=s.replace(marker, '\n'.join(lines)+'\n'+marker)
p.write_text(s)
PY
test -f "$lab/joint.rs"
printf '%s\n' 'include!("../../lab/internet-2027/103-templates/joint.rs");' > core/examples/templates103_joint.rs
git diff --check
