"""Collects the program folder (exe + data + viewer + menu + providers) and, optionally, the portable zip.
Usage: python scripts/stage_app.py <exe> <stage-dir> [portable.zip]"""
import os, pathlib, shutil, sys, zipfile

root = pathlib.Path(__file__).resolve().parent.parent
exe = pathlib.Path(sys.argv[1])
stage = pathlib.Path(sys.argv[2])
zip_out = pathlib.Path(sys.argv[3]) if len(sys.argv) > 3 else None
if stage.exists():
    shutil.rmtree(stage)
stage.mkdir(parents=True)
shutil.copy2(exe, stage / exe.name)
shutil.copytree(root / "data", stage / "data", ignore=shutil.ignore_patterns("*.pyc", "research"))
shutil.copytree(root / "viewer", stage / "viewer", ignore=shutil.ignore_patterns("node_modules", "*.pyc", "mock-server.mjs", "README.md"))
shutil.copytree(root / "app" / "ui", stage / "menu")
shutil.copy2(root / "providers.toml", stage / "providers.toml")
guide = "PREVIEW-26-RU.txt" if os.getenv("AIWORLD_PREVIEW") == "1" else "README-RU.txt"
shutil.copy2(root / "docs" / guide, stage / "ПРОЧТИ-МЕНЯ.txt")
print(f"staged {sum(1 for p in stage.rglob('*') if p.is_file())} files in {stage}")

if zip_out:
    (stage / "portable.flag").write_text("Пока этот файл лежит рядом с программой, миры и настройки хранятся в папке UserData рядом с ней.\n", encoding="utf-8")
    zip_out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p in sorted(stage.rglob("*")):
            if p.is_file():
                product = "AI World Preview" if os.getenv("AIWORLD_PREVIEW") == "1" else "AI World"
                z.write(p, pathlib.PurePosixPath(product) / p.relative_to(stage).as_posix())
    (stage / "portable.flag").unlink()
    print(f"{zip_out}  {zip_out.stat().st_size / 1e6:.1f} MB")
