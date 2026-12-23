"""Native acceptance only in Windows Sandbox or a disposable hosted Windows runner."""
import argparse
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
    def check_tree(path):
        for n,h in m["files"].items():
            if n!="portable.flag": require(filehash(path/n)==h,"staged bytes differ: "+n)
        check_binary(path/EXE,version)
    with tempfile.TemporaryDirectory(prefix="lab188-native-") as temp:
        root=Path(temp)
        with zipfile.ZipFile(folder/ZIP) as z: z.extractall(root)
        home=root/PRODUCT;check_tree(home); require((home/"portable.flag").is_file(),"missing portable marker")
        first=play(home/EXE,True,home/"Lab188Data",sha,version)
        last=play(home/EXE,True,home/"Lab188Data",sha,version,first)
        require(not profile.exists(),"portable wrote installed profile");unchanged()
        check_binary(folder/SETUP,version)
        params=["/VERYSILENT","/SUPPRESSMSGBOXES","/NORESTART"]
        # Existing unrelated folder with a generic Inno-looking filename: do not adopt it.
        install.mkdir(parents=True)
        control=install/"unins000.exe"; control.write_bytes(b"fixture only; not an executable")
        refused=subprocess.run([str(folder/SETUP),*params],timeout=120)
        require(refused.returncode!=0 and list(install.iterdir())==[control] and
                control.read_bytes()==b"fixture only; not an executable", "installer adopted unmanaged directory")
        control.unlink();install.rmdir()
        saved=None
        for _ in range(2):
            subprocess.run([str(folder/SETUP),*params],check=True,timeout=180)
            check_tree(install);require(not (install/"portable.flag").exists(),"installer included portable marker")
            saved=play(install/EXE,False,profile,sha,version,saved)
            unchanged()
        db=profile/"worlds"/saved[0]/"world.db"
        before=filehash(db)
        subprocess.run([str(install/"unins000.exe"),*params],check=True,timeout=120)
        for _ in range(50):
            if not (install/EXE).exists(): break
            time.sleep(.1)
        require(not (install/EXE).exists() and filehash(db)==before,"uninstall lost save or left application")
        unchanged()
        return dict(commit=sha,version=version,manifest_sha256=pin,portable=last,installed=saved,
                    unchanged_control_profiles=2,unmanaged_install_refused=refused.returncode,
                    bytes={n:(folder/n).stat().st_size for n in (ZIP,SETUP)},
                    artifacts=m["artifacts"],retained_synthetic_save_sha256=before)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("downloaded_bundle",type=Path)
    p.add_argument("version");p.add_argument("commit");p.add_argument("manifest_sha256")
    a=p.parse_args()
    print(json.dumps(accept(a.downloaded_bundle.resolve(),a.version,a.commit,a.manifest_sha256)))
