"""A deliberately corrupted public filter must fail the privacy regression."""
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

root = Path(__file__).resolve().parents[2]
with TemporaryDirectory() as temp:
    isolated = Path(temp)
    for folder in ("scripts/overview", "viewer/app/core", "viewer/app/pages/overview"):
        shutil.copytree(root / folder, isolated / folder)
    shutil.copy2(root / "viewer/app/desktop.css", isolated / "viewer/app/desktop.css")
    module = isolated / "viewer/app/pages/overview/stories.js"
    src = module.read_text(encoding="utf-8")
    module.write_text(src.replace("['world', 'В мире']", "['world', 'В мире'], ['secret', 'SECRET']"),
                      encoding="utf-8")
    result = subprocess.run(["node", "--test", "--test-reporter=tap", "scripts/overview/stories.test.mjs"],
                            cwd=isolated, stdout=subprocess.PIPE, text=True, encoding="utf-8")
    failed = [row for row in result.stdout.splitlines() if row.startswith("not ok")]
    assert result.returncode != 0 and len(failed) == 1 and "секретные поля" in failed[0], result.stdout
    print("Negative control detected:", failed[0])
