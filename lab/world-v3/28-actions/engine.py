"""Build against the locked workspace library, then use only a private Sim."""
import json
import os
from pathlib import Path
import subprocess
import tempfile


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False)


def build():
    # Cargo supplies the matching artifact paths; never glob stale hashes.
    result = subprocess.run(
        ["cargo", "build", "--locked", "-p", "aiworld-core", "--lib",
         "--message-format=json-render-diagnostics"],
        check=True, cwd=ROOT, stdout=subprocess.PIPE, encoding="utf-8")
    libs, search = {}, set()
    for row in map(json.loads, result.stdout.splitlines()):
        search.update(row.get("linked_paths", []))
        if row["reason"] == "compiler-artifact":
            for path in row["filenames"]:
                if path.endswith((".rlib", ".so", ".dll", ".dylib")):
                    search.add(f"dependency={Path(path).parent}")
                if path.endswith(".rlib"):
                    libs[row["target"]["name"]] = Path(path)
    core = libs["aiworld_core"]
    out = core.parent / ("action-lab-28.exe" if os.name == "nt" else "action-lab-28")
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        exe = Path(tmp) / out.name
        subprocess.run([
            "rustc", "--edition=2024", str(HERE / "bridge.rs"),
            *(f"-L{entry}" for entry in sorted(search)),
             "--extern", f"aiworld_core={core}",
            "--extern", f"serde_json={libs['serde_json']}",
            "--extern", f"anyhow={libs['anyhow']}", "-o", str(exe),
        ], cwd=ROOT, check=True)
        exe.replace(out)
    return out


class Bridge:
    def __init__(self):
        self.process = subprocess.Popen(
            [build()], cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            text=True, encoding="utf-8")

    def close(self):
        self.process.stdin.close()
        self.process.stdout.close()
        if self.process.wait(timeout=10):
            raise RuntimeError("Rust bridge failed")

    def send(self, **request):
        print(encode(request), file=self.process.stdin, flush=True)
        line = self.process.stdout.readline()
        if not line:
            raise RuntimeError("no authoritative engine response")
        return json.loads(line)


class Journal:
    """One isolated Sim at a time. Only internal scheduler commands go to Rust.

    Delivery deduplication is separate from command idempotence. Restart uses a
    trusted local checkpoint, never model input or a production log.
    """
    def __init__(self, bridge, seed, cash):
        self.bridge = bridge
        self.seed, self.cash = seed, cash
        self.origin = bridge.send(cmd="start", seed=seed, cash=cash)
        self.records = []
        self.commands = {}
        self._pending = None

    @property
    def last(self):
        return self.records[-1] if self.records else self.origin

    def deliver(self, receipt, now):
        if receipt["minute"] > now:
            raise ValueError("future receipt")
        n = receipt["seq"] - self.origin["seq"] - 1
        if 0 <= n < len(self.records):
            if receipt != self.records[n]:
                raise ValueError("conflicting duplicate")
            return False
        if n != len(self.records) or receipt != self._pending:
            raise ValueError("not the next trusted receipt")
        self.records.append(receipt)
        self._pending = None
        return True

    def act(self, key, minute, actor, intent, steps):
        request = dict(cmd="act", minute=minute, actor=actor, intent=intent, steps=steps)
        if key in self.commands:
            old, index = self.commands[key]
            if encode(request) != old:
                raise ValueError("reused operation id")
            return self.records[index]
        if minute <= self.last.get("minute", -1):
            raise ValueError("clock regression or overlapping turn")
        payouts = [p for p in steps if p["kind"] == "transfer"]
        if payouts:
            lane = (actor, payouts[0]["to"] == 4)
            used = {(r["event"]["id"], a["primitive"]["to"] == 4)
                    for r in self.records for a in r["event"]["actions"]
                    if a["ok"] and a["primitive"]["kind"] == "transfer"}
            if len(steps) != 1 or lane in used:
                raise ValueError("one fee and one competing payment per trial")
        row = self.bridge.send(**request)
        event = row["event"]
        if (row["minute"] != minute or event["type"] != "action_resolved"
                or event["id"] != actor or event["intent"] != intent):
            raise ValueError("misdirected receipt")
        self._pending = row
        self.deliver(row, minute)
        self.commands[key] = encode(request), len(self.records) - 1
        return row

    def checkpoint(self):
        return encode([self.seed, self.cash, self.origin, list(self.commands.items()),
                       self.records])

    @classmethod
    def resume(cls, bridge, checkpoint):
        seed, cash, origin, commands, records = json.loads(checkpoint)
        restored = cls(bridge, seed, cash)
        if restored.origin != origin or len(commands) != len(records):
            raise ValueError("wrong starting world or torn checkpoint")
        for n, (key, (raw, index)) in enumerate(commands):
            args = json.loads(raw)
            if index != n or args.pop("cmd") != "act" or key in restored.commands:
                raise ValueError("invalid replay order")
            if restored.act(key, **args) != records[n]:
                raise ValueError("engine replay mismatch")
        return restored
