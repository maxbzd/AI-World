"""One local server. No endpoint setting, proxy, provider, redirects or retries on inference."""

import hashlib
import http.client
import json
import os
import secrets
import socket
import subprocess
import tempfile
import time
from pathlib import Path


def peak(pid):
    try:
        for line in Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith("VmHWM:"):
                return int(line.split()[1])
    except OSError:
        pass
    return None


class Local:
    def __init__(self, binary, model, log, threads):
        with model.open("rb") as f:
            self.digest = hashlib.file_digest(f, "sha256").hexdigest()
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.key = secrets.token_hex(24)
        env = {k: v for k, v in os.environ.items() if not k.startswith(("LLAMA_", "HF_"))}
        with tempfile.TemporaryDirectory() as private:
            auth = Path(private) / "access"
            auth.write_text(self.key + "\n", encoding="ascii")
            self.proc = subprocess.Popen(
                [
                    str(binary.resolve()),
                    "-m",
                    str(model.resolve()),
                    "--offline",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(self.port),
                    "--api-key-file",
                    str(auth),
                    "--no-webui",
                    "-ngl",
                    "0",
                    "-np",
                    "1",
                    "-c",
                    "1024",
                    "-t",
                    str(threads),
                    "-tb",
                    str(threads),
                ],
                env=env,
                stdout=log,
                stderr=log,
            )
            try:
                end = time.monotonic() + 120
                while self.proc.poll() is None and time.monotonic() < end:
                    try:
                        if self.query("GET", "/health").get("status") == "ok":
                            return
                    except (OSError, ValueError, http.client.HTTPException):
                        pass
                    time.sleep(0.1)
                raise RuntimeError("local server did not start")
            except BaseException:
                self.close()
                raise

    def close(self):
        self.proc.terminate()
        try:
            self.proc.wait(10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()

    def query(self, method, path, data=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=90)
        try:
            conn.request(
                method,
                path,
                json.dumps(data).encode() if data else None,
                {"Content-Type": "application/json", "Authorization": "Bearer " + self.key},
            )
            resp = conn.getresponse()
            if resp.status != 200:
                raise ValueError(f"local inference HTTP {resp.status}")
            return json.loads(resp.read(32768))
        finally:
            conn.close()

    def __call__(self, prompt, choices):
        req = dict(
            prompt=prompt,
            temperature=0.0,
            seed=49,
            n_predict=24,
            cache_prompt=False,
            stop=["<|im_end|>"],
            return_tokens=False,
        )
        if choices:
            req["grammar"] = "root ::= " + " | ".join(json.dumps(s) for s in choices)
        start = time.perf_counter()
        out = self.query("POST", "/completion", req)
        return dict(
            text=out["content"],
            complete=out["stop_type"] in {"eos", "word"} and not out["truncated"],
            input=out["tokens_evaluated"],
            output=out["tokens_predicted"],
            seconds=time.perf_counter() - start,
        )
