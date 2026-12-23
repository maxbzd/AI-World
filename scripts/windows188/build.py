"""Build/verify a private Lab 188 package. No uploads, downloads, or release actions."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[2]
PRODUCT = "AI World Lab 188"
EXE = "AIWorld-Lab188.exe"
ZIP = "AIWorld-Lab188-portable.zip"
SETUP = "AIWorld-Lab188-Setup.exe"
MUST = {EXE, "providers.toml", "menu/menu.js", "menu/studio-cast.css",
        "viewer/app/desktop.css", "viewer/app/pages/scene-lines.js", "ПРОЧТИ-МЕНЯ.txt",
        "data/world/kyiv-2019/world.toml", "data/world/kyiv-2019/catalog.toml"}
SHA = re.compile(r"[0-9a-f]{40}\Z")
VERSION = re.compile(r"(?:0|[1-9][0-9]{0,4})(?:\.(?:0|[1-9][0-9]{0,4})){2}\Z")


def validate_version(value):
    if not VERSION.fullmatch(value) or any(int(n) > 65535 for n in value.split(".")):
        raise ValueError("three numeric Windows version components required")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def filehash(path):
    with path.open("rb") as stream:
        h = hashlib.sha256()
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def resources(root, sha):
    raw = subprocess.check_output(["git", "-C", str(root), "ls-tree", "-rz", sha, "--",
        "app/ui", "data", "viewer", "providers.toml", "docs/PREVIEW-26-RU.txt",
        "lab/internet-2027/188-windows/GUIDE.txt"])
    for entry in raw.split(b"\0"):
        if not entry:
            continue
        meta, name = entry.split(b"\t", 1)
        path = name.decode("utf-8")
        parts = PurePosixPath(path).parts
        if ("node_modules" in parts or (parts[0] == "data" and "research" in parts) or
            parts[-1] in ("mock-server.mjs", "README.md") or path.endswith(".pyc")
            or path == "docs/PREVIEW-26-RU.txt"):
            continue
        dest = (path.replace("app/ui/", "menu/", 1) if path.startswith("app/ui/") else
                "ПРОЧТИ-МЕНЯ.txt" if path.endswith("/GUIDE.txt") else path)
        mode, typ, oid = meta.decode().split()
        if mode not in ("100644", "100755") or typ != "blob":
            raise ValueError("non-regular resource: " + path)
        yield root / path, dest, oid


def stage(root, sha, exe, target):
    target.mkdir()
    shutil.copyfile(exe, target / EXE)
    for src, name, oid in resources(root, sha):
        data = src.read_bytes()
        # Verify the exact Git resource bytes, not a possibly dirty stage directory.
        if hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest() != oid:
            raise ValueError(f"resource bytes differ from git: {name} (use core.autocrlf=false)")
        p = target / name
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("xb") as f:
            f.write(data)
    files = {p.relative_to(target).as_posix() for p in target.rglob("*") if p.is_file()}
    if not MUST <= files or len(list((target / "viewer/plates").glob("city-*.jpg"))) != 8:
        raise ValueError("incomplete R6 resources")
    return files


def make_zip(staged, output, files):
    with zipfile.ZipFile(output, "x", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for name in sorted(files):
            z.write(staged / name, PRODUCT + "/" + name)
        z.writestr(PRODUCT + "/portable.flag", b"Lab188\n")


def verify(folder, sha, version, trusted):
    """trusted is the independent SHA-256 of manifest.json provided out of band."""
    validate_version(version)
    if not SHA.fullmatch(sha) or not re.fullmatch(r"[0-9a-f]{64}", trusted):
        raise ValueError("invalid pin")
    raw = (folder / "manifest.json").read_bytes()
    if digest(raw) != trusted:
        raise ValueError("manifest checksum mismatch")
    manifest = json.loads(raw)
    if (manifest["channel"], manifest["commit"], manifest["version"]) != ("lab188", sha, version):
        raise ValueError("unexpected channel, SHA, or version")
    if set(manifest["artifacts"]) != {ZIP, SETUP}:
        raise ValueError("unexpected artifact set")
    for name, expected in manifest["artifacts"].items():
        if filehash(folder / name) != expected:
            raise ValueError("artifact checksum mismatch: " + name)
    entries = manifest["files"]
    if not MUST | {"portable.flag"} <= set(entries):
        raise ValueError("incomplete package")
    with zipfile.ZipFile(folder / ZIP) as z:
        names = z.namelist()
        if len(set(x.casefold() for x in names)) != len(names):
            raise ValueError("duplicate or case-colliding member")
        if {PRODUCT + "/" + x for x in entries} != set(names):
            raise ValueError("ZIP inventory mismatch")
        for info in z.infolist():
            name = info.filename[len(PRODUCT) + 1:]
            if (not name or any(x in ("", ".", "..") or x.endswith((".", " "))
                or re.search(r'[<>:"\\|?*\x00-\x1f]', x)
                or x.split(".")[0].upper() in {"CON","PRN","AUX","NUL",*(f"COM{i}" for i in range(1,10)),*(f"LPT{i}" for i in range(1,10))}
                for x in name.split("/")) or stat.S_ISLNK(info.external_attr >> 16)):
                raise ValueError("invalid Windows member")
            with z.open(info) as f:
                h = hashlib.sha256()
                for chunk in iter(lambda: f.read(1024 * 1024), b""):
                    h.update(chunk)
            if h.hexdigest() != entries[name]:
                raise ValueError("resource checksum mismatch: " + name)
    return manifest


def build(out, version):
    if os.name != "nt":
        raise SystemExit("Native Windows toolchain required; no package produced.")
    validate_version(version)
    if out.exists():
        raise ValueError("choose a new output directory")
    if subprocess.check_output(["git","status","--porcelain","--untracked-files=normal"],cwd=ROOT):
        raise ValueError("build requires clean tracked and untracked working tree")
    sha = subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip()
    iscc = shutil.which("iscc") or str(Path(os.environ["ProgramFiles(x86)"]) / "Inno Setup 6" / "ISCC.exe")
    if not Path(iscc).is_file():
        raise ValueError("install Inno Setup 6 on the disposable Windows runner")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".lab188-",dir=out.parent) as tmp:
        t = Path(tmp); staged = t/"stage"; bundle = t/"bundle"; bundle.mkdir()
        env = dict(os.environ, AIWORLD_LAB188="1", AIWORLD_PREVIEW="1", AIWORLD_VERSION=version,
                   AIWORLD_COMMIT=sha, CARGO_TARGET_DIR=str(t/"target"), LAB188_STAGE=str(staged), LAB188_OUT=str(bundle))
        subprocess.run(["cargo","build","--locked","--release","-p","aiworld-app"],cwd=ROOT,env=env,check=True)
        exe = t/"target/release/AIWorld.exe"
        if exe.read_bytes()[:2] != b"MZ":
            raise ValueError("not a Windows executable")
        files = stage(ROOT,sha,exe,staged)
        make_zip(staged,bundle/ZIP,files)
        subprocess.run([iscc, str(ROOT/"installer/Lab188.iss")],env=env,check=True)
        manifest = dict(channel="lab188",commit=sha,version=version,
                        artifacts={n:filehash(bundle/n) for n in (ZIP,SETUP)},
                        files={**{n:filehash(staged/n) for n in sorted(files)}, "portable.flag":digest(b"Lab188\n")})
        path=bundle/"manifest.json"; path.write_text(json.dumps(manifest,ensure_ascii=False,sort_keys=True)+"\n",encoding="utf-8")
        pin=filehash(path)
        verify(bundle,sha,version,pin)
        if out.exists():
            raise FileExistsError(out)
        bundle.rename(out)
        print(json.dumps(dict(commit=sha,version=version,manifest_sha256=pin,artifacts=manifest["artifacts"])))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action",required=True)
    for cmd in ("build","verify"):
        p=sub.add_parser(cmd);p.add_argument("directory",type=Path);p.add_argument("version")
        if cmd=="verify":
            p.add_argument("commit");p.add_argument("manifest_sha256")
    args=parser.parse_args()
    if args.action=="build": build(args.directory.resolve(),args.version)
    else:
        verify(args.directory.resolve(),args.commit,args.version,args.manifest_sha256)
        print("verified package bytes and pinned inventory; native run is separate")
