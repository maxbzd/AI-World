#!/usr/bin/env python3
"""Opt-in offline player over the real AI World core. Python 3.10+, no weights bundled."""
import argparse
import contextlib
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import stat
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROFILES = {"rules": (0, 0), "cpu": (2, 0), "gpu": (2, -1)}
MIB = 1024 * 1024


class OfflineError(Exception):
    pass


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(MIB), b""):
            h.update(block)
    return h.hexdigest()


def local_file(path):
    if path is None:
        raise OfflineError("Нужен путь к существующему локальному GGUF. Для игры без весов: --profile rules.")
    # Reject remote URI and Windows UNC before stat/open (which itself can touch the network).
    if "://" in str(path) or str(path).startswith(("//", "\\\\")):
        raise OfflineError("Разрешён только файл на локальном диске, не URL или UNC.")
    path = Path(path).expanduser()
    try:
        if not stat.S_ISREG(path.stat().st_mode):
            raise OfflineError("Это не обычный файл GGUF.")
        with path.open("rb") as f:
            if f.read(4) != b"GGUF":
                raise OfflineError("Файл без заголовка GGUF.")
    except OSError as e:
        raise OfflineError("Локальные веса недоступны; ничего не скачано. Для правил: --profile rules.") from e
    return path


class Backend:
    def __init__(self, profile, weights, seed):
        self.profile = profile
        self.model = None
        self.weight_id = None
        self.calls = 0
        self.failed = 0
        if profile == "rules":
            if weights is not None:
                raise OfflineError("Режим правил не использует веса. Уберите --weights или выберите cpu/gpu.")
            return
        path = local_file(weights)
        try:
            import llama_cpp
        except ImportError as e:
            raise OfflineError("Локальный llama-cpp-python не установлен. Режим правил доступен без него.") from e
        if profile == "gpu" and not llama_cpp.llama_supports_gpu_offload():
            raise OfflineError("Эта сборка не поддерживает GPU offload. GPU не засчитан; выберите cpu.")
        threads, layers = PROFILES[profile]
        self.weight_id = digest(path)
        self.model = llama_cpp.Llama(model_path=str(path), n_ctx=8192, n_threads=threads,
                                    n_gpu_layers=layers, seed=seed % (2**31-1), verbose=False)

    def chat(self, messages, tokens, json_mode=True):
        if self.model is None:
            raise OfflineError("Правила не являются моделью.")
        kwargs = {"messages": messages, "temperature": 0.0, "max_tokens": min(tokens, 3000)}
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        try:
            answer = self.model.create_chat_completion(**kwargs)
            if not isinstance(answer["choices"][0]["message"]["content"], str):
                raise ValueError("empty completion")
            self.calls += 1
            return answer
        except Exception:
            self.failed += 1
            raise


@contextlib.contextmanager
def engine_profile(backend, scratch):
    # Do not import provider lists, environment keys, proxy settings or experimental game toggles.
    keep = {"PATH", "SYSTEMROOT", "WINDIR", "TMP", "TEMP", "TMPDIR", "LANG", "LC_ALL", "TZ"}
    env = {k: v for k, v in os.environ.items() if k.upper() in keep}
    env.update(NO_PROXY="*", no_proxy="*")
    if backend.model is None:
        yield ["--mind", "mock"], env
        return
    alias = "local-" + backend.weight_id
    token = secrets.token_hex(24)

    class Chat(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            if self.path != "/v1/chat/completions" or not hmac.compare_digest(
                    self.headers.get("Authorization", ""), "Bearer " + token):
                self.send_error(403)
                return
            try:
                n = int(self.headers["Content-Length"])
                if not 1 <= n <= MIB:
                    raise ValueError()
                body = json.loads(self.rfile.read(n))
                if body["model"] != alias or not isinstance(body["messages"], list):
                    raise ValueError()
                result = backend.chat(body["messages"], int(body["max_tokens"]), "response_format" in body)
                result = dict(result, model=alias)
                raw = json.dumps(result).encode()
            except Exception:
                self.send_error(422, "Local completion unavailable")
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    # Ephemeral IPv4 loopback only. Never trust a user-controlled base URL or redirect.
    server = HTTPServer(("127.0.0.1", 0), Chat)
    class_timeout = 20
    def request_with_timeout():
        request, addr = original()
        request.settimeout(class_timeout)
        return request, addr
    original = server.get_request
    server.get_request = request_with_timeout
    with server:
        port = server.server_port
        conf = Path(scratch) / "local.toml"
        conf.write_text('[[mind]]\nname="' + alias + '"\nmodel="' + alias +
                        '"\nbase_url="http://127.0.0.1:' + str(port) +
                        '/v1"\napi_key_env="AIWORLD_OFFLINE_SESSION"\nrpm=1000\nmax_attempts=1\n'
                        'timeout_secs=180\noutput_cap=3000\n', encoding="utf-8")
        env["AIWORLD_OFFLINE_SESSION"] = token
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield ["--mind", alias, "--providers", str(conf)], env
        finally:
            server.shutdown()
            thread.join()
            conf.unlink(missing_ok=True)


def db_open(path):
    con = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    con.execute("PRAGMA query_only=ON")
    return con


def snapshot(db):
    """Owner-only summaries. Do not expose private names, biographies, thoughts, DMs or payloads."""
    with contextlib.closing(db_open(db)) as con:
        # One consistent snapshot even if the live engine commits while read is open.
        con.execute("BEGIN")
        root = con.execute("SELECT payload FROM events WHERE kind='world_created' ORDER BY seq LIMIT 1").fetchone()
        now = con.execute("SELECT value FROM meta WHERE key='now'").fetchone()
        if not root or not now:
            raise OfflineError("Нет заголовка или времени мира.")
        root = json.loads(root[0])
        counts = dict(con.execute("SELECT kind, count(*) FROM events GROUP BY kind"))
        rows = con.execute("SELECT seq,t,payload FROM events WHERE kind='action_resolved' ORDER BY seq")
        attempts = carried = 0
        last = None
        for seq, at, payload in rows:
            for action in json.loads(payload)["actions"]:
                attempts += 1
                if action["ok"] is True:
                    carried += 1
                    # Native events can be appended out of game-time order. Ties use journal seq.
                    if last is None or (at, seq) > (last["at_minute"], last["seq"]):
                        last = {"seq": seq, "at_minute": at}
        calls = [{"kind": k, "engine": m, "rows": n} for k, m, n in con.execute(
            "SELECT kind,model,count(*) FROM llm_calls GROUP BY kind,model ORDER BY kind,model")]
        source = dict(con.execute("SELECT coalesce(json_extract(payload,'$.source'), 'unknown'),count(*) "
                                  "FROM events WHERE kind='reflected' GROUP BY 1 ORDER BY 1"))
        return {"seed": root["seed"], "now_minute": int(now[0]), "event_counts": counts,
                "actions_seen": attempts, "actions_carried_out": carried, "last_carried_out": last,
                "reflection_sources": source, "cache_by_engine": calls}


def render_reading(s, backend=None):
    counts = s["event_counts"]
    last = s["last_carried_out"]
    facts = [
        ("time", f"С начала календаря прошло {s['now_minute']} мин."),
        ("decisions", f"Журнал содержит решений: {counts.get('reflected', 0)}."),
        ("actions", f"Из {s['actions_seen']} рассмотренных действий выполнено {s['actions_carried_out']}."),
    ]
    if last:
        facts.append(("effect", f"Последнее выполненное действие: запись №{last['seq']}, минута {last['at_minute']}."))
    # The model may select salience, not invent prose, people or facts. Attribution reflects this.
    keys = [k for k, _ in facts]
    selected = ["effect" if last else "actions", "decisions", "time"]
    selector = "rules"
    if backend and backend.model is not None:
        out = backend.chat([{"role": "system", "content": "Выбери три разные темы для комментария и пересказа. "
                             "Верни JSON {\"topics\":[key,key,key]}. Первая тема главная."},
                            {"role": "user", "content": json.dumps(dict(facts), ensure_ascii=False)}], 80)
        selected = json.loads(out["choices"][0]["message"]["content"]).get("topics")
        if (not isinstance(selected, list) or len(selected) != 3 or
            any(not isinstance(k,str) or k not in keys for k in selected) or len(set(selected)) != 3):
            raise OfflineError("Локальная модель не выбрала три допустимые темы. Ответ не опубликован.")
        selector = "local_weights:" + backend.weight_id
    strings = dict(facts)
    return {"comment": strings[selected[0]], "retelling": " ".join(strings[k] for k in selected),
            "selection_source": selector, "wording_source": "event_templates", "published": False}


def native(binary, pack, db, cmd, args, env):
    start = time.perf_counter()
    proc = subprocess.run([str(binary), cmd, "--db", str(db), "--pack", str(pack), *args],
                          env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=1800)
    if proc.returncode:
        raise OfflineError(f"Ядро: {cmd}, код {proc.returncode}: " + proc.stderr.decode("utf-8","replace")[-550:])
    return (time.perf_counter()-start)*1000


def play(a):
    output = Path(a.output).resolve()
    if output.exists():
        raise OfflineError("Каталог результата уже существует. Используйте read; существующий мир не изменён.")
    binary = Path(a.binary).resolve()
    if not binary.is_file():
        raise OfflineError("Не найден бинарник aiworld. Соберите cargo build --locked -p aiworld-core --bin aiworld.")
    pack = Path(a.pack).resolve()
    if not 14 <= a.age <= 100:
        raise OfflineError("Возраст нового персонажа: от 14 до 100 лет.")
    if not 1 <= a.residents <= 3000 or not 1 <= a.days <= 365 or not 0 <= a.seed < 2**64:
        raise OfflineError("Допустимо: 1–3000 жителей, 1–365 дней и seed u64.")
    backend = Backend(a.profile, a.weights, a.seed)
    # Stage the *entire* result. A failed cast or interrupted inference cannot publish a half-world.
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".offline-", dir=output.parent) as tmp:
        dest = Path(tmp) / "result"
        dest.mkdir()
        db = dest / "world.sqlite"
        timings = {}
        with engine_profile(backend, tmp) as (flags, env):
            timings["new"] = native(binary, pack, db, "new", ["--seed",str(a.seed),"--residents",str(a.residents)], env)
            timings["hero"] = native(binary, pack, db, "add-person",
                ["--name",a.hero,"--invented","--sex",a.sex,"--age",str(a.age),"--about",a.about,*flags], env)
            with contextlib.closing(db_open(db)) as con:
                hero = con.execute("SELECT subject,seq FROM events WHERE kind='born' ORDER BY seq DESC LIMIT 1").fetchone()
                portrait = con.execute("SELECT seq FROM events WHERE kind='portrait' AND subject=?",(hero[0],)).fetchone()
                if not portrait:
                    raise OfflineError("Портрет не появился в журнале; весь временный мир отменён.")
            before = snapshot(db)
            timings["days"] = native(binary, pack, db, "run",
                ["--days",str(a.days),"--parallel","0",*flags], env)
        after = snapshot(db)
        if after["now_minute"]-before["now_minute"] != 1440*a.days:
            raise OfflineError("Длительность в журнале не совпала с запросом.")
        started = time.perf_counter()
        reading = render_reading(after, backend)
        timings["reading"] = (time.perf_counter()-started)*1000
        result = {"schema":1,"profile":a.profile,"weights_sha256":backend.weight_id,
                  "native_sha256":digest(binary),"days":a.days,"hero":{"id":hero[0],"born_seq":hero[1],"portrait_seq":portrait[0]},
                  "new_events":sum(after["event_counts"].values())-sum(before["event_counts"].values()),
                  "elapsed_ms":timings,"native_day_ms":timings["days"]/a.days,
                  "model_completions":backend.calls,"failed_completions":backend.failed,
                  "provider_charge":0,"vram_measured_bytes":None,"world":after,"reading":reading}
        (dest/"session.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        # Concurrent publisher cannot overwrite a populated directory.
        dest.rename(output)
        return result


def main(argv=None):
    p = argparse.ArgumentParser(description="Автономный профиль AI World. Не загружает модели и не использует облако.")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("profiles",help="Сравнить требования и происхождение ответов до запуска.")
    x = sub.add_parser("play",help="Создать отдельный вымышленный мир, героя и запустить игру.")
    x.add_argument("--output",required=True)
    x.add_argument("--binary",default=str(ROOT/"target"/"release"/("aiworld.exe" if os.name=="nt" else "aiworld")))
    x.add_argument("--pack",default=str(ROOT/"data/world/kyiv-2019"))
    x.add_argument("--profile",choices=PROFILES,default="rules")
    x.add_argument("--weights",help="Личный локальный GGUF, только для cpu/gpu.")
    x.add_argument("--seed",type=int,default=18401)
    x.add_argument("--residents",type=int,default=12)
    x.add_argument("--days",type=int,default=1)
    x.add_argument("--hero",default="Мира Ветрова")
    x.add_argument("--age",type=int,default=29,help="Возраст, заданный явно (14–100); из текста не угадывается.")
    x.add_argument("--sex",choices=("female","male"),default="female")
    x.add_argument("--about",default="Вымышленная жительница: рисует и хочет открыть мастерскую.")
    r=sub.add_parser("read",help="Перечитать фактический журнал ранее созданного мира, не продвигая время.")
    r.add_argument("--world",required=True,type=Path)
    a=p.parse_args(argv)
    try:
        if a.cmd=="profiles":
            obj={"rules":{"weights_required":False,"network":"none","source":"mock-v1 / rules"},
                 "cpu":{"weights_required":"local GGUF + llama-cpp-python","threads":2,
                        "context_tokens":8192,"gpu_layers":0,"network":"private loopback"},
                 "gpu":{"weights_required":"local GGUF + GPU-capable llama-cpp-python","threads":2,
                        "context_tokens":8192,"gpu_layers_requested":"all","vram_measured":False,
                        "network":"private loopback"}}
        elif a.cmd=="play":
            obj=play(a)
        else:
            world=snapshot(a.world)
            obj={"world":world,"reading":render_reading(world)}
        print(json.dumps(obj,ensure_ascii=False,indent=2))
        return 0
    except (OfflineError,OSError,ValueError,TypeError,KeyError,sqlite3.Error,subprocess.TimeoutExpired,RuntimeError) as e:
        print(f"Автономный профиль: {e}",file=sys.stderr)
        return 2


if __name__=="__main__":
    sys.exit(main())
