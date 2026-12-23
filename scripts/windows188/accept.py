"""Native acceptance only in Windows Sandbox or a disposable hosted Windows runner."""
import argparse
import configparser
import stat
import json
import os
from pathlib import Path
import secrets
import subprocess
import tempfile
import time
import urllib.request
import zipfile
from build import PRODUCT, EXE, ZIP, SETUP, verify, filehash


def require(value, reason):
    if not value:
        raise RuntimeError(reason)


def disposable():
    return os.name == "nt" and (
        (os.getenv("GITHUB_ACTIONS") == "true" and os.getenv("RUNNER_ENVIRONMENT") == "github-hosted")
        or os.getenv("USERNAME", "").lower() == "wdagutilityaccount")


def check_binary(path, version):
    env=dict(os.environ, LAB188_FILE=str(path))
    text=subprocess.check_output(["powershell.exe","-NoProfile","-NonInteractive","-Command",
        "(Get-Item -LiteralPath $env:LAB188_FILE).VersionInfo.FileVersion"],env=env,text=True).strip()
    require(text in (version,version+".0"),"PE file version mismatch: "+text)


INNO_REQUIRED = {"Lab188Identity.ini","unins000.exe","unins000.dat"}
INNO_OPTIONAL = {"unins000.msg"}
REGKEY = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\{CA937DA2-163E-44D5-A008-3FC580B2BA67}_is1"


def inventory(path):
    # Do not follow symlinks / directory junctions. The accepted tree is freshly staged.
    def regular(p):
        st=p.lstat()
        require(not stat.S_ISLNK(st.st_mode) and
                not getattr(st,"st_file_attributes",0)&0x400, "redirected inventory path")
        return st
    if not path.exists():
        require(not path.is_symlink(),"dangling inventory root")
        return set()
    require(stat.S_ISDIR(regular(path).st_mode),"not a directory")
    files=set()
    def fail_walk(error):
        raise error
    for current, dirs, names in os.walk(path, followlinks=False,onerror=fail_walk):
        for d in dirs:
            require(stat.S_ISDIR(regular(Path(current)/d).st_mode),"invalid inventory directory")
        for name in names:
            p=Path(current)/name
            require(stat.S_ISREG(regular(p).st_mode),"invalid inventory file")
            files.add(p.relative_to(path).as_posix())
    return files


def check_inventory(path, members, portable):
    names=inventory(path)
    wanted=set(members)
    if not portable:
        wanted.discard("portable.flag")
    required=wanted if portable else wanted|INNO_REQUIRED
    optional=set() if portable else INNO_OPTIONAL
    require(required<=names<=required|optional,
            f"inventory mismatch missing={sorted(required-names)} unexpected={sorted(names-(required|optional))}")
    for n in wanted:
        require(filehash(path/n)==members[n],"staged bytes differ: "+n)
    if not portable:
        p=configparser.ConfigParser(interpolation=None)
        raw=(path/"Lab188Identity.ini").read_bytes()
        p.read_string(raw.decode("utf-16" if raw.startswith((b"\xff\xfe",b"\xfe\xff")) else "utf-8-sig"))
        require(p.get("identity","app",fallback="")=="AIWorld-Lab188-CA937DA2","wrong owner marker")


def windows_registration():
    import winreg
    found=[]
    # Explicit views: allow duplicate reads of an HKCU shared key, not HKLM installs.
    for label,hive in (("HKCU",winreg.HKEY_CURRENT_USER),("HKLM",winreg.HKEY_LOCAL_MACHINE)):
        for view in (winreg.KEY_WOW64_32KEY,winreg.KEY_WOW64_64KEY):
            try:key=winreg.OpenKey(hive,REGKEY,0,winreg.KEY_READ|view)
            except FileNotFoundError:continue
            with key:
                def read(name):
                    try:return str(winreg.QueryValueEx(key,name)[0])
                    except FileNotFoundError:return ""
                row=dict(hive=label,install=read("InstallLocation"),uninstall=read("UninstallString").strip('"'),
                         name=read("DisplayName"),version=read("DisplayVersion"))
                if row not in found:found.append(row)
    return tuple(found)


def shell_programs():
    p=subprocess.check_output(["powershell.exe","-NoProfile","-NonInteractive","-Command",
        "[Environment]::GetFolderPath('Programs')"],text=True).strip()
    require(p,"cannot resolve current user's Programs folder")
    return Path(p)


def shortcut_target(shortcut):
    require(shortcut.is_file(),"missing shortcut")
    env=dict(os.environ,LAB188_SHORTCUT=str(shortcut))
    out=subprocess.check_output(["powershell.exe","-NoProfile","-NonInteractive","-Command",
        "(New-Object -ComObject WScript.Shell).CreateShortcut($env:LAB188_SHORTCUT).TargetPath"],env=env,text=True).strip()
    require(out,"shortcut has no target");return Path(out)


def check_registration(install,shortcut,target,records,version):
    require(shortcut.is_file() and target.resolve()==(install/EXE).resolve(),"wrong Lab188 shortcut")
    require(len(records)==1,"installation registration missing, duplicated, or in wrong hive")
    r=records[0]
    require(r["hive"]=="HKCU" and r["name"] in (PRODUCT+" version "+version, PRODUCT+" "+version) and r["version"]==version and
            Path(r["install"]).resolve()==install.resolve() and
            Path(r["uninstall"]).resolve()==(install/"unins000.exe").resolve(),
            "registration does not identify Lab188 path and version")


def check_uninstalled(install,shortcut,records,db,previous_hash):
    residual=inventory(install)
    require(not residual,"leftover files: "+str(sorted(residual)))
    require(not shortcut.exists() and not shortcut.is_symlink(),"leftover shortcut")
    require(not records,"leftover registration")
    require(db.is_file() and filehash(db)==previous_hash,"uninstall changed save")


def wait_for_removal(install, shortcut, db, previous_hash, *, timeout=30, interval=.25):
    # Inno's temporary uninstall clone can delete a file between listdir and lstat.
    # A raced scan is INCONCLUSIVE, never an empty tree. Only retry that specific
    # exception while waiting; do not swallow access or inventory validation errors.
    deadline=time.monotonic()+timeout
    consecutive=0
    while time.monotonic()<deadline:
        try:
            absent=not inventory(install) and not shortcut.exists() and not shortcut.is_symlink() and not windows_registration()
            consecutive=consecutive+1 if absent else 0
        except FileNotFoundError:
            consecutive=0
        if consecutive>=2:
            break
        time.sleep(interval)
    else:
        raise RuntimeError("uninstall did not produce a stable clean receipt before deadline")
    # A final independent observation (including the save hash) stays strict.
    check_uninstalled(install,shortcut,windows_registration(),db,previous_hash)


def play(exe, portable, profile, sha, version, saved=None):
    port = 19189 if portable else 19188
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    def call(path, data=None):
        req=urllib.request.Request(f"http://127.0.0.1:{port}" + path,
            None if data is None else json.dumps(data).encode(),
            {"X-AIWorld":"1","Content-Type":"application/json"})
        with opener.open(req,timeout=90) as r:
            return json.load(r)
    env={k:v for k,v in os.environ.items() if not k.upper().startswith("AIWORLD_")
         and k.upper() in {"TEMP","TMP","SYSTEMROOT","PATH","WINDIR","USERPROFILE","APPDATA","LOCALAPPDATA","COMSPEC","USERNAME","PROGRAMFILES","PROGRAMFILES(X86)"}}
    env.update(AIWORLD_NO_BROWSER="1")
    with subprocess.Popen([str(exe)],cwd=exe.parent,env=env) as proc:
        try:
            for _ in range(120):
                require(proc.poll() is None,"program exited before handshake")
                try:
                    ping=call("/app/api/ping")
                except OSError:
                    time.sleep(.25);continue
                require(ping["pid"]==proc.pid,"port belongs to another process")
                break
            else:
                raise RuntimeError("no handshake")
            state=call("/app/api/state")
            require(state["os"]=="windows" and state["commit"]==sha and state["version"]==version and
                    state["preview"] and not state["check_updates"] and state["port"]==port and
                    state["portable"]==portable and Path(state["data_dir"]).resolve()==profile.resolve(),"wrong runtime identity")
            if saved:
                key,old_time,old_digest=saved
                call(f"/app/api/worlds/{key}/open",{})
                w=call("/api/world")
                require((w["now_minutes"],w["digest"])==(old_time,old_digest),"reopen changed save")
            else:
                require(state["n_worlds"]==0,"expected an unused synthetic profile")
                key=call("/app/api/worlds",{"name":"Lab188","seed":18831 if portable else 18847,"residents":16})["id"]
            call("/api/run",{"days":1})
            w=call("/api/world");require(w["now_minutes"]==(saved[1] if saved else 0)+1440,"game clock did not advance")
            call("/app/api/quit",{"force":True})
            require(proc.wait(timeout=30)==0,"program quit failed")
            return (key,w["now_minutes"],w["digest"])
        finally:
            if proc.poll() is None:
                proc.terminate()


def accept(folder,version,sha,pin):
    require(disposable(), "Refusing install outside a disposable Windows environment")
    m=verify(folder,sha,version,pin)
    roaming=Path(os.environ["APPDATA"]); local=Path(os.environ["LOCALAPPDATA"])
    install=local/"Programs"/PRODUCT; profile=roaming/PRODUCT
    require(not install.exists() and not profile.exists(),"use a fresh VM; no reuse of existing profiles")
    # Refuse a VM already used for stable or Preview. Synthetic controls prove preservation.
    controls=[roaming/"AI World",roaming/"AI World Preview"]
    require(all(not d.exists() for d in controls),"nonempty control environment")
    nonce=secrets.token_bytes(32)
    for d in controls:
        d.mkdir();(d/"sentinel.test").write_bytes(nonce)
    def unchanged():
        require(all(list(d.iterdir())==[d/"sentinel.test"] and (d/"sentinel.test").read_bytes()==nonce
                    for d in controls),"another channel's profile changed")
    shortcut=shell_programs()/(PRODUCT+".lnk")
    require(not shortcut.exists() and not windows_registration(),"Lab188 already registered")
    def check_tree(path,portable):
        check_inventory(path,m["files"],portable)
        check_binary(path/EXE,version)
    with tempfile.TemporaryDirectory(prefix="lab188-native-") as temp:
        root=Path(temp)
        with zipfile.ZipFile(folder/ZIP) as z: z.extractall(root)
        home=root/PRODUCT;check_tree(home,True); require((home/"portable.flag").is_file(),"missing portable marker")
        first=play(home/EXE,True,home/"Lab188Data",sha,version)
        last=play(home/EXE,True,home/"Lab188Data",sha,version,first)
        require(not profile.exists(),"portable wrote installed profile");unchanged()
        require(not shortcut.exists() and not windows_registration(),"portable wrote installed shortcut/registration")
        check_binary(folder/SETUP,version)
        params=["/VERYSILENT","/SUPPRESSMSGBOXES","/NORESTART"]
        # Existing unrelated folder with a generic Inno-looking filename: do not adopt it.
        install.mkdir(parents=True)
        control=install/"unins000.exe"; control.write_bytes(b"fixture only; not an executable")
        refused=subprocess.run([str(folder/SETUP),*params],timeout=120)
        require(refused.returncode!=0 and list(install.iterdir())==[control] and
                control.read_bytes()==b"fixture only; not an executable", "installer adopted unmanaged directory")
        require(not shortcut.exists() and not windows_registration(),"refused installer registered itself")
        control.unlink();install.rmdir()
        saved=None
        for _ in range(2):
            subprocess.run([str(folder/SETUP),*params],check=True,timeout=180)
            check_tree(install,False)
            check_registration(install,shortcut,shortcut_target(shortcut),windows_registration(),version)
            saved=play(install/EXE,False,profile,sha,version,saved)
            unchanged()
        db=profile/"worlds"/saved[0]/"world.db"
        before=filehash(db)
        subprocess.run([str(install/"unins000.exe"),*params],check=True,timeout=120)
        wait_for_removal(install,shortcut,db,before)
        unchanged()
        return dict(commit=sha,version=version,manifest_sha256=pin,portable=last,installed=saved,
                    unchanged_control_profiles=2,exact_install_inventory=True,clean_uninstall_receipt=True,
                    unmanaged_install_refused=refused.returncode,
                    bytes={n:(folder/n).stat().st_size for n in (ZIP,SETUP)},
                    artifacts=m["artifacts"],retained_synthetic_save_sha256=before)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("downloaded_bundle",type=Path)
    p.add_argument("version");p.add_argument("commit");p.add_argument("manifest_sha256")
    a=p.parse_args()
    print(json.dumps(accept(a.downloaded_bundle.resolve(),a.version,a.commit,a.manifest_sha256)))
