"""Assembles the Windows distribution folder and zips it. Usage: python scripts/make_zip.py <dir-with-exes> [out.zip]"""
import pathlib, shutil, sys, zipfile

root = pathlib.Path(__file__).resolve().parent.parent
exe_dir = pathlib.Path(sys.argv[1])
out = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else root / "dist" / "AI-World-Windows.zip"
stage = root / "dist" / "AI-World-Windows"
if stage.exists():
    shutil.rmtree(stage)
stage.mkdir(parents=True)

for exe in ("aiworld.exe", "aiworld-server.exe"):
    shutil.copy2(exe_dir / exe, stage / exe)
shutil.copytree(root / "data", stage / "data", ignore=shutil.ignore_patterns("*.pyc", "research"))
shutil.copytree(root / "viewer", stage / "viewer", ignore=shutil.ignore_patterns("node_modules", "*.pyc", "mock-server.mjs"))
shutil.copy2(root / "providers.toml", stage / "providers.toml")
for f in (root / "dist-template").iterdir():
    shutil.copy2(f, stage / f.name)

out.parent.mkdir(parents=True, exist_ok=True)
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    for p in sorted(stage.rglob("*")):
        if p.is_file():
            z.write(p, pathlib.PurePosixPath("AI-World-Windows") / p.relative_to(stage).as_posix())
print(f"{out}  {out.stat().st_size / 1e6:.1f} MB, {sum(1 for _ in stage.rglob('*') if _.is_file())} files")
