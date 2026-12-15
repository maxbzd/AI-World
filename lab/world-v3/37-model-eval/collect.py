"""Frozen paired run on two explicit, local-only llama.cpp servers."""
import argparse
import hashlib
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler

from cases import corpus, SYSTEM

MODELS = {"qwen05": 37370, "qwen15": 37371}
REPEAT = ("C01.0", "C02.0", "E01.0", "E06.0", "D01", "I01", "P01", "L01.chosen")
CAP = {"create": 1800, "edit": 240, "fill": 520}
HERE = Path(__file__).resolve().parent


def canonical(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def digest(obj):
    return hashlib.sha256(canonical(obj).encode()).hexdigest()


def sequence():
    cases = corpus()
    # Paired editor baseline first. Both phrasings stay in the same family.
    return [k for v in (0, 1, None) for k, c in cases.items()
            if c.get("variant") == v] + [code + ":repeat" for code in REPEAT]


def prompts(actual):
    result = {}
    cases = corpus()
    for index, code in enumerate(sequence()):
        key = code.split(":")[0]
        case = cases[key]
        task = case["task"]
        if task in ("create", "edit"):
            request = dict(actual[key])
            request.pop("model")
        else:
            request = dict(temperature=0.55, response_format={"type": "json_object"},
                           messages=[dict(role="system", content=SYSTEM[task]),
                                     dict(role="user", content=case["message"])])
        request.update(max_tokens=CAP.get(task, 220), seed=370000 + index)
        result[code] = request
    return result


def manifest(batch):
    return dict(cases_sha256=digest(corpus()), order=sequence(),
                requests={code: digest(p) for code, p in batch.items()})


class StopRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def call(alias, code, request):
    url = f"http://127.0.0.1:{MODELS[alias]}/v1/chat/completions"
    req = Request(url, data=canonical(dict(request, model=alias)).encode(),
                  headers={"Content-Type": "application/json"})
    row = dict(model=alias, id=code, sha256=digest(request), source="local")
    start = time.perf_counter()
    try:
        with build_opener(ProxyHandler({}), StopRedirect()).open(req, timeout=180) as fd:
            data = json.loads(fd.read(2_000_000))
        if data["model"] != alias:
            row["error"] = "provider_substitution"
        else:
            choice = data["choices"][0]
            row.update(finish=choice["finish_reason"], text=choice["message"]["content"],
                       tokens={k: data.get("usage", {}).get(k) for k in
                               ("prompt_tokens", "completion_tokens", "total_tokens")})
    except HTTPError as e:
        row["error"] = f"http_{e.code}"
    except TimeoutError:
        row["error"] = "timeout"
    except (OSError, ValueError, KeyError, IndexError, TypeError) as e:
        row["error"] = type(e).__name__
    row["ms"] = round((time.perf_counter() - start) * 1000)
    return row


def main():
    p = argparse.ArgumentParser()
    p.add_argument("operation", choices=("freeze", "collect"))
    p.add_argument("requests", type=Path)
    p.add_argument("destination", type=Path)
    args = p.parse_args()
    batch = prompts(json.loads(args.requests.read_text(encoding="utf-8")))
    stamp = manifest(batch)
    if args.operation == "freeze":
        with args.destination.open("x", encoding="utf-8") as fd:
            json.dump(stamp, fd, ensure_ascii=False, indent=2)
            fd.write("\n")
        return
    if stamp != json.loads((HERE/"freeze.json").read_text(encoding="utf-8")):
        raise SystemExit("Другой корпус или другие запросы; не сравнивать результаты как парные")
    with args.destination.open("x", encoding="utf-8") as fd, ThreadPoolExecutor(2) as pool:
        for i, (code, request) in enumerate(batch.items()):
            order = list(MODELS)[::1 if i % 2 == 0 else -1]
            jobs = [pool.submit(call, m, code, request) for m in order]
            rows = [f.result() for f in jobs]
            for r in rows:
                print(canonical(r), file=fd, flush=True)
            print(code, [(r["model"], r.get("finish") or r.get("error"), r["ms"]) for r in rows], flush=True)
            if i == 0 and any("error" in r for r in rows):
                raise SystemExit("Неверная или недоступная локальная конфигурация")


if __name__ == "__main__":
    main()
