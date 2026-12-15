"""Single-process owner of a local llama.cpp CPU child. Never downloads models."""
from __future__ import annotations
import ctypes
import hashlib
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
from time import monotonic, sleep
from urllib.error import HTTPError

from studio import compact, post

SHA3 = "626b4a6678b86442240e33df819e00132d3ba7dddfe1cdc4fbb18e0a9615c62d"
SHA05 = "74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db"
MIB = 1024 * 1024


def memory_mib():
    if os.name == "nt":
        class Status(ctypes.Structure):
            _fields_ = [("length",ctypes.c_uint32),("load",ctypes.c_uint32)] + [
                (name,ctypes.c_uint64) for name in ("total","free","pages","page_free","v","vf","ext")]
        s = Status()
        s.length = ctypes.sizeof(s)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)):
            raise OSError("Не удалось измерить свободную RAM")
        return s.free // MIB
    return int(Path("/proc/meminfo").read_text().split("MemAvailable:")[1].split()[0]) // 1024


def check(server, model, expected=SHA3, mapped=False):
    server, model = Path(server).resolve(strict=True), Path(model).resolve(strict=True)
    if not server.is_file() or not model.is_file() or model.suffix.lower() != ".gguf":
        raise ValueError("Выберите исполняемый файл llama-server и локальный файл GGUF")
    with model.open("rb") as f:
        if f.read(4) != b"GGUF":
            raise ValueError("Файл не в формате GGUF")
        f.seek(0)
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    if digest != expected.lower() or len(expected) != 64:
        raise ValueError("SHA-256 не совпал: запуск отменён")
    free = memory_mib()
    reserve = 600 if mapped else 1200 + model.stat().st_size // MIB
    # mapped is only for a research host with weights already in tmpfs.
    if free < reserve:
        raise MemoryError(f"Свободно {free} МиБ RAM, требуется не менее {reserve} МиБ; "
                          "закройте приложения или выберите меньшую модель.")
    return server, model, free


def local_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1",0))
        return s.getsockname()[1]


def peak(pid):
    if os.name == "nt":
        from ctypes import wintypes
        class Counters(ctypes.Structure):
            _fields_ = [("cb",wintypes.DWORD),("faults",wintypes.DWORD)] + [
                (k,ctypes.c_size_t) for k in "peak rss p pp n np pg pgp".split()]
        c = Counters()
        c.cb = ctypes.sizeof(c)
        kernel = ctypes.windll.kernel32
        kernel.OpenProcess.restype = wintypes.HANDLE
        handle = kernel.OpenProcess(0x410,False,pid)
        if handle:
            try:
                if ctypes.windll.psapi.GetProcessMemoryInfo(wintypes.HANDLE(handle),ctypes.byref(c),c.cb):
                    return c.peak // MIB
            finally:
                kernel.CloseHandle(wintypes.HANDLE(handle))
        return None
    try:
        return int(Path(f"/proc/{pid}/status").read_text().split("VmHWM:")[1].split()[0]) // 1024
    except (OSError,IndexError,ValueError):
        return None


class Local:
    def __init__(self, server, model, expected=SHA3, mapped=False, ctx=7168, threads=3):
        self.server, self.model, self.free = check(server,model,expected,mapped)
        self.key = secrets.token_hex(20)
        self.port = local_port()
        self.url = "http://127.0.0.1:" + str(self.port)
        self.ctx, self.threads = str(ctx), str(threads)

    def __enter__(self):
        cmd = [str(self.server),"--offline","--no-webui","--host","127.0.0.1","--port",str(self.port),
               "-m",str(self.model),"-a","author45","-t",self.threads,"-tb",self.threads,
               "-np","1","-c",self.ctx,"-cram","0","-ngl","0","--threads-http","2",
               "-b","128","-ub","64","--no-repack","--no-warmup"]
        # Session-only local access token, never saved or passed on command line.
        env = {k:v for k,v in os.environ.items() if not k.startswith(("LLAMA_", "HF_"))}
        env.update(LD_LIBRARY_PATH=str(self.server.parent), LLAMA_API_KEY=self.key,
                   HF_HUB_OFFLINE="1", HTTP_PROXY="http://127.0.0.1:1",HTTPS_PROXY="http://127.0.0.1:1")
        self.proc = subprocess.Popen(cmd,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            for _ in range(180):
                if self.proc.poll() is not None:
                    raise RuntimeError("llama-server остановился: проверьте версию, файл и память")
                try:
                    status = post(self.url,"/health",None,timeout=1,auth=self.key)
                    if status.get("status")=="ok":
                        return self
                except OSError:
                    pass
                sleep(.5)
            raise TimeoutError("Не удалось загрузить локальные веса за 90 с")
        except BaseException:
            self.close()
            raise

    def close(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()

    def __exit__(self,*_):
        self.close()

    def ask(self, body):
        body = dict(body,model="author45")
        result = {"sha":hashlib.sha256(compact(body).encode()).hexdigest()}
        start = monotonic()
        try:
            if self.proc.poll() is not None:
                raise RuntimeError("process_down")
            data = post(self.url,"/v1/chat/completions",body,timeout=240,auth=self.key)
            if data["model"] != "author45":
                raise RuntimeError("model_mismatch")
            choice = data["choices"][0]
            result.update(text=choice["message"]["content"],finish=choice["finish_reason"],
                          tokens=[data["usage"]["prompt_tokens"],data["usage"]["completion_tokens"]])
        except HTTPError as ex:
            result.update(error=f"HTTP {ex.code}")
        except (OSError,KeyError,IndexError,TypeError,ValueError,RuntimeError) as ex:
            result.update(error=type(ex).__name__)
        result.update(ms=round((monotonic()-start)*1000), peak_mib=peak(self.proc.pid))
        return result
