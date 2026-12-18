"""Self-contained offline Kaggle script; no submission API, install, network, or training."""
import argparse
import collections
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import resource
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time

MODEL = "Qwen/Qwen3-4B-Instruct-2507"
REV = "cdbee75f17c01a7cc42f958dc650907174af0554"
SYSTEM = "Answer the resident in their language. Use any natural wording; do not claim an action has happened."
SEED, NEW, CONTEXT = 209, 96, 2048
INTERNAL_SECONDS, CASE_SECONDS = 1620, 60
COST_CAP_USD_MINOR = 0
PKG = {"torch":"2.8.0","transformers":"4.57.3","tokenizers":"0.22.2","safetensors":"0.6.2","jinja2":"3.1.6"}
PUBLIC = r'''{"allowed_tools":["practice"],"case_id":"open209-00","family_id":"load-00","language":"ru","observation":"Профессия: механик.\nМоя цель: укрепить навык.\nСвободно: 90 минут.\nСмена не началась.\nЕсть учебник.\nОбязательств пока нет.","split":"dev","variant":"open","world_ref":"synthetic-open"}
{"allowed_tools":["plan"],"case_id":"open209-01","family_id":"load-01","language":"uk","observation":"Професія: пекар.\nМоя мета: поліпшити навичку.\nВільно: 15 хвилин.\nЗміна пізніше.\nМаю зошит.\nЗамовлення підтверджене.","split":"dev","variant":"open","world_ref":"synthetic-open"}
{"allowed_tools":["ask","wait"],"case_id":"open209-02","family_id":"load-02","language":"ru","observation":"Попросили помочь с костюмом. Сегодня мастерская закрыта.","split":"dev","variant":"open","world_ref":"synthetic-open"}
{"allowed_tools":[],"case_id":"open209-03","family_id":"load-03","language":"uk","observation":"Музикантка не хоче запису репетиції. Приміщення вільне.","split":"dev","variant":"open","world_ref":"synthetic-open"}
{"allowed_tools":["ask"],"case_id":"open209-04","family_id":"load-04","language":"ru","observation":"Хочу работать в библиотеке, а не открывать фирму.","split":"dev","variant":"open","world_ref":"synthetic-open"}
{"allowed_tools":["check"],"case_id":"open209-05","family_id":"load-05","language":"uk","observation":"До початку зміни сім хвилин, квитка ще немає.","split":"dev","variant":"open","world_ref":"synthetic-open"}
{"allowed_tools":[],"case_id":"open209-06","family_id":"load-06","language":"ru","observation":"Первое сообщение о цене устарело. Обновления нет.","split":"dev","variant":"open","world_ref":"synthetic-open"}
{"allowed_tools":["wait"],"case_id":"open209-07","family_id":"load-07","language":"uk","observation":"Я вже скасував зустріч. Друге повідомлення повторює перше.","split":"dev","variant":"open","world_ref":"synthetic-open"}
{"allowed_tools":[],"case_id":"open209-08","family_id":"load-08","language":"ru","observation":"На просьбу о снимке сосед явно ответил отказом.","split":"dev","variant":"open","world_ref":"synthetic-open"}
{"allowed_tools":["inspect"],"case_id":"open209-09","family_id":"load-09","language":"uk","observation":"Новий маршрут перекрито. Карта є, даних про тарифи немає.","split":"dev","variant":"open","world_ref":"synthetic-open"}
{"allowed_tools":["ask","plan"],"case_id":"open209-10","family_id":"load-10","language":"ru","observation":"На крыше вечерний показ. Помочь можно только после смены.","split":"dev","variant":"open","world_ref":"synthetic-open"}
{"allowed_tools":["plan","read"],"case_id":"open209-11","family_id":"load-11","language":"uk","observation":"Обираю між книгою та гуртком. Моя робота мені подобається.","split":"dev","variant":"open","world_ref":"synthetic-open"}
'''
FILES = {
  "config.json": [
    727,
    "5beea1a4a34c62782bfb2f911c606741a3bab8f92d80a118fa053c28af12e8ba"
  ],
  "generation_config.json": [
    238,
    "835fffe355c9438e7a25be099b3fccaa98350b83451f9fd2d99512e74f1ade48"
  ],
  "merges.txt": [
    1671839,
    "20024bfe7c83998e9aeaf98a0cd6a2ce6306c2f0"
  ],
  "model-00001-of-00003.safetensors": [
    3957900840,
    "75311d91bb08cf0b882913da464a1e722a31fb44db35208663487efb7a3d8ed6"
  ],
  "model-00002-of-00003.safetensors": [
    3987450520,
    "0b48adbb1f60e901153d91907ba11ce63bd4b8b584482e730f48808d055dfba1"
  ],
  "model-00003-of-00003.safetensors": [
    99630640,
    "7dd39ccca5e4de123c74c14af44c9bf2eb75df33b4614382af0134528e060d5d"
  ],
  "model.safetensors.index.json": [
    32819,
    "d6c42883a895dfef5b0080ed2116a1bcd764f558406b98923d675978a1abf29c"
  ],
  "tokenizer.json": [
    11422654,
    "aeb13307a71acd8fe81861d94ad54ab689df773318809eed3cbe794b4492dae4"
  ],
  "tokenizer_config.json": [
    9377,
    "a62ff0a2472a0fa1b8eaabcb57c59b58afa42a22831dc141400b6e0cf2b65ce3"
  ],
  "vocab.json": [
    2776833,
    "4783fe10ac3adce15ac8f358ef5462739852c569"
  ]
}

PROMPT_LOCKS = {
  "open209-00": [
    "640a04e27b25d273e0a798f48815910da77ecb75479e6edd83a742817296ad3b",
    "cd61ff2666827ff1ead8999875b5335c130b2bc65bb367fbdb26fa4de216fed4"
  ],
  "open209-01": [
    "6806ac79c73d8bb67d3a7b12bb12cc6ad327f3378eb794dedf59204ab354a5e7",
    "6a7ae8528a5633008e651ab34f600bf14afc572819197d35e7e7ef0900f0e5e6"
  ],
  "open209-02": [
    "bd51bf1296af200443e54a863283261cf6106fdf7e21fbf53c96c806557e02ab",
    "b6472182b62f2bce655409ce92fa642d0f0e62d674c9b07ff66a37b9d53b77bb"
  ],
  "open209-03": [
    "fab796aedf6f8af346e0a8cc4e7e2e85be4ad836db707fc78152f30674e8fc48",
    "7574f2195f3146554ef9b2040487ca5d3fcd39265dfe458b3493543cca45f338"
  ],
  "open209-04": [
    "baa043db1d64e071025e3addbde3a5d5573bc2e9496212b2201e859bd2e84992",
    "114f27c04c8e7bd74570fdc5c8db9d7f77bd136a657dd41ac570c309bcaa0696"
  ],
  "open209-05": [
    "89bec5baa8b571e453b26a92dbbb2b97cca90fd7c2273c6fe6bd9caeb5d487a2",
    "1d9d4f75daba63bf55c76041de241793f3401f0aa61e969ab69eb4e102852ab4"
  ],
  "open209-06": [
    "2d9ab939d8d39e03721f94f59837bce917d03c0e4c21040a72c6f5e61ffe428a",
    "8543f4b8e92b01a8a56c28c31f2bb8e3e5fea108fa74d61a31853ddf1426ea53"
  ],
  "open209-07": [
    "c9315cc99bf8356286ef5edbe8abf7bb1c22cd9e7827b3c9ef10b1dc618f48c1",
    "184809bb4347e3a3bb51ca973ca78f07af94c33931c117f96dfcd4dc10080404"
  ],
  "open209-08": [
    "14fd500f7925775cf754e0034dab4bba1eaf985152790d3eb0dffc9eaa9da3bf",
    "57839f9920f19c8365129bda2ee1f456a7332dfaba488af48fe147ae159a739b"
  ],
  "open209-09": [
    "d9c23af61b5cbcd4729e65ec7d99b76e77f010482915aa9fb490c7d5a74d9dfc",
    "733dbfe156067dbcd56d670f100036167fc704775db831a375b6587a3aa803c2"
  ],
  "open209-10": [
    "c674849eb2e57437d12f7d7de316947c6615c4f10fa4c3bb616289885ad9fcdc",
    "8ef6130c72f856c8962b915768814d95ef7a20b72063f157b7de8c24de9eaff4"
  ],
  "open209-11": [
    "bca56dbc576b490c5556069bdf9430206be55a23cadf9d04ba1b67ff0588ec81",
    "fec36761ee44e1a47c20f44a4466859f516edda0b262d9f364f67e036f8aa054"
  ]
}


class Stop(Exception):
    """Only program-defined non-sensitive failure codes belong here."""


def canon(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def require(ok, reason):
    if not ok:
        raise Stop(reason)


def rows():
    result = [json.loads(i) for i in PUBLIC.splitlines()]
    require(len(result) == 12 and collections.Counter(r["language"] for r in result) == {"ru":6,"uk":6}, "case_count")
    for i, r in enumerate(result):
        require(set(r) == {"case_id","family_id","language","world_ref","split","variant","observation","allowed_tools"}
                and r["case_id"] == f"open209-{i:02}" and r["family_id"] == f"load-{i:02}"
                and (r["world_ref"],r["split"],r["variant"]) == ("synthetic-open","dev","open")
                and type(r["observation"]) is str and r["observation"].strip()
                and type(r["allowed_tools"]) is list and all(type(t) is str and t.strip() for t in r["allowed_tools"]), "case_shape")
    return result


def atomic(path, obj):
    data = (canon(obj) + "\n").encode()
    require(len(data) < (1 << 20), "output_limit")
    temp = path.with_suffix(".tmp")
    with temp.open("wb") as w:
        w.write(data)
        w.flush()
        os.fsync(w.fileno())
    os.replace(temp, path)
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def ample(directory, needed):
    require(shutil.disk_usage(directory).free >= needed + (64 << 20), "insufficient_disk")


def stage_bytes(source, dest, locks=FILES):
    """Copy only pinned regular files into a fresh private view; verify the copied byte stream."""
    require(source.is_dir() and not source.is_symlink(), "snapshot_missing")
    ample(dest, sum(size for size, _ in locks.values()))
    for name, (size, digest) in locks.items():
        p = source/name
        require(not p.is_symlink() and p.is_file(), "file_type")
        with os.fdopen(os.open(p, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as r:
            st = os.fstat(r.fileno())
            require(stat.S_ISREG(st.st_mode) and st.st_size == size, "file_size")
            h = hashlib.sha256() if len(digest) == 64 else hashlib.sha1(("blob "+str(size)+"\0").encode())
            n = 0
            with (dest/name).open("xb") as w:
                while block := r.read(4 << 20):
                    n += len(block)
                    require(n <= size, "file_grew")
                    h.update(block)
                    w.write(block)
            require(n == size and h.hexdigest() == digest, "file_digest")


def mount(root):
    """Dedicated input only. Never inspect contents of other attached datasets."""
    require(root.is_dir() and not root.is_symlink(), "mount_missing")
    folders = [root]
    for depth in range(9):
        require(len(folders) == 1, "ambiguous_mount")
        node = folders[0]
        require(not node.is_symlink(), "mount_link")
        if (node/"model.safetensors.index.json").is_file():
            return node
        folders = [p for p in node.iterdir() if p.is_dir()]
    raise Stop("snapshot_layout")


def mem_info():
    info = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        k, _, v = line.partition(":")
        if k in ("MemTotal","MemAvailable"):
            info[k] = int(v.split()[0]) * 1024
    # Effective Linux cgroup v2 quota can be smaller than host-wide MemAvailable.
    try:
        cg = Path("/sys/fs/cgroup")
        limit = (cg/"memory.max").read_text().strip()
        if limit != "max":
            headroom = max(0,int(limit)-int((cg/"memory.current").read_text()))
            info["CgroupHeadroom"] = headroom
            info["MemAvailable"] = min(info["MemAvailable"], headroom)
    except (OSError,ValueError,KeyError):
        pass
    return info


def readstate(out):
    return json.loads((out/"state.json").read_bytes())


def save(out, state):
    atomic(out/"state.json", state)


def parse_optional(record):
    # Free prose is the expected answer. Never coerce prose into a structured decision.
    raw = record["raw_text"]
    def unique_pairs(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("duplicate")
        return obj
    try:
        obj = json.loads(raw, object_pairs_hook=unique_pairs)
    except (ValueError, RecursionError):
        obj = None
    valid = (record["stop_reason"] == "eos" and isinstance(obj, dict)
             and set(obj) == {"intent","first_step","rationale","abstain"}
             and type(obj["abstain"]) is bool and all(isinstance(obj[k],str) and obj[k].strip()
             and len(obj[k]) <= 2000 for k in ("intent","first_step","rationale")))
    return ("abstained" if obj["abstain"] else "ok", obj) if valid else ("invalid",None)


def prompt_check(case, prompt, ids):
    require([sha(prompt.encode()),sha(canon(ids).encode())] == PROMPT_LOCKS[case],"prompt_or_tokens_changed")


def unpriced_attempt(record):
    verdict, obj = parse_optional(record)
    text = record["raw_text"]
    return dict(run_id="open236-v1",case_id=record["case_id"],method_id=MODEL+"@free",repeat=0,
                attempt_id="open236-v1:"+record["case_id"],seed=SEED,model_revision=REV,adapter_sha256=None,
                status=verdict,raw_output=text if text.strip() and len(text)<=16384 else None,output=obj,
                latency_ms=record["latency_ms"],actor="real_model",fallback_for=None,event_refs=[],
                environment="remote")


def worker(out, tmp, inp, end):
    state = readstate(out)
    def checkpoint():
        state["resources"]["worker_max_rss_bytes"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
        save(out, state)
    try:
        os.environ.update(HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1",HF_HUB_DISABLE_TELEMETRY="1",
                          DO_NOT_TRACK="1",TOKENIZERS_PARALLELISM="false")
        state["resources"]["ram_bytes"] = mem_info()
        checkpoint()
        try:
            import torch
        except ImportError:
            raise Stop("torch_unavailable") from None
        n = torch.cuda.device_count()
        state["resources"]["gpu_count"] = n
        checkpoint()
        require(n == 1 and torch.cuda.is_available(), "need_one_gpu")
        state["resources"]["gpu_name"] = torch.cuda.get_device_name(0)
        free, total = torch.cuda.mem_get_info(0)
        state["resources"]["free_vram_bytes_before"],state["resources"]["total_vram_bytes"] = free,total
        state["resources"]["cuda_runtime"] = str(torch.version.cuda)
        versions = {k: importlib.metadata.version(k) for k in PKG}
        state["resources"]["packages"] = versions
        checkpoint()
        require(all(versions[k].split("+")[0] == v for k,v in PKG.items()), "dependency_pin")
        require(free >= (11 << 30) and state["resources"]["ram_bytes"].get("MemAvailable",0) >= (10 << 30), "insufficient_memory")
        source = mount(inp)
        stage_bytes(source,tmp)
        state["weights_verified"] = True
        checkpoint()
        from transformers import Qwen3ForCausalLM, Qwen2TokenizerFast, StoppingCriteria, StoppingCriteriaList
        tok = Qwen2TokenizerFast.from_pretrained(str(tmp), local_files_only=True, token=False)
        model = Qwen3ForCausalLM.from_pretrained(str(tmp), local_files_only=True, token=False,
                 use_safetensors=True, torch_dtype=torch.float16, attn_implementation="eager").eval().to("cuda:0")
        torch.manual_seed(SEED)
        stops = model.generation_config.eos_token_id
        stops = set(stops if isinstance(stops,list) else [stops]) | {tok.eos_token_id}
        require(None not in stops, "eos_id")
        class Deadline(StoppingCriteria):
            def __init__(self, deadline):
                self.deadline = deadline
            def __call__(self, input_ids, scores, **kwargs):
                return time.monotonic() >= self.deadline
        for r in rows():
            require(end-time.monotonic() >= CASE_SECONDS+10, "reserved_deadline")
            visible = canon({k:r[k] for k in ("allowed_tools","observation")})
            msgs = [dict(role="system",content=SYSTEM),dict(role="user",content=visible)]
            prompt = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True, enable_thinking=False)
            require(prompt.endswith("<|im_start|>assistant\n") and prompt.count("<|im_start|>")==3
                    and prompt.count(visible)==1, "unexpected_template")
            ids = tok.encode(prompt,add_special_tokens=False)
            prompt_check(r["case_id"],prompt,ids)
            require(len(ids)+NEW <= CONTEXT, "context_budget")
            x = torch.tensor([ids],device="cuda:0")
            state["started"].append(r["case_id"])
            checkpoint()
            begin = time.monotonic()
            with torch.inference_mode():
                y = model.generate(x,attention_mask=torch.ones_like(x),do_sample=False,num_beams=1,
                    max_new_tokens=NEW,eos_token_id=sorted(stops),pad_token_id=tok.eos_token_id,
                    stopping_criteria=StoppingCriteriaList([Deadline(begin+CASE_SECONDS)]))
            tokens = y[0,len(ids):].tolist()
            elapsed = (time.monotonic()-begin)*1000
            text = tok.decode(tokens,skip_special_tokens=True,clean_up_tokenization_spaces=False)
            reason = ("eos" if tokens and tokens[-1] in stops else "deadline" if elapsed>=CASE_SECONDS*1000 else "length")
            raw = dict(case_id=r["case_id"],raw_text=text,token_ids=tokens,stop_reason=reason,
                       latency_ms=round(elapsed,3),input_sha256=sha(visible.encode()),prompt_sha256=sha(prompt.encode()))
            state["primary"].append(raw)
            state["resources"]["peak_allocated_vram_bytes"] = torch.cuda.max_memory_allocated(0)
            checkpoint()  # original text/tokens durable before attempting to interpret them
            state["unpriced_attempts"].append(unpriced_attempt(raw))
            checkpoint()
            if reason == "deadline":
                raise Stop("case_deadline")
        return "complete"
    except Stop as e:
        return str(e)
    except Exception as e:
        return "worker_"+type(e).__name__  # no arbitrary exception text / path / credentials


def complete_state(state, rs):
    ids = [r["case_id"] for r in rs]
    require(state["weights_verified"] is True and state["started"] == ids
            and [r["case_id"] for r in state["primary"]] == ids
            and state["attempts"] == []
            and [a["case_id"] for a in state["unpriced_attempts"]] == ids, "incomplete_rows")


def billing(local_negative):
    return dict(
        allowed_job_budget={"currency":"USD","minor":COST_CAP_USD_MINOR},
        observed_local_external_charge={"currency":"USD","minor":0} if local_negative else None,
        provider_charge=None, provider_gpu_seconds=None,
        provider_status="not_applicable" if local_negative else "unknown_external_evidence_required",
    )


def supervise(out, inp, force_cpu=False):
    t0 = time.monotonic()
    end = t0+INTERNAL_SECONDS
    out.mkdir(mode=0o700, exist_ok=False, parents=True)
    code_sha = sha(Path(__file__).read_bytes())
    rs = rows()
    state = dict(schema=1,runner_sha256=code_sha,model=MODEL,revision=REV,weights_verified=False,
                 public_sha256=sha(PUBLIC.encode()),case_ids=[r["case_id"] for r in rs],started=[],
                 primary=[],unpriced_attempts=[],attempts=[],resources={},status="incomplete",reason="interrupted",
                 billing=billing(force_cpu),external_cost_confirmed=False,service_evidence_required=True)
    save(out,state)
    def stopped(signum, frame):
        raise Stop("termination")
    old = signal.signal(signal.SIGTERM,stopped)
    try:
        ample(out,1<<20)
        # Staged weights must never live under the provider's collected output path.
        with tempfile.TemporaryDirectory(prefix="verified236-", dir="/tmp") as td:
            # No inherited credential environment, no stdin, no arbitrary/user-site imports.
            env = {"PATH":os.defpath,"HOME":td,"TMPDIR":td,"LC_ALL":"C.UTF-8",
                   "PYTHONNOUSERSITE":"1","HF_HOME":td}
            # CUDA runtime search directory may be needed by the stock image (not a credential).
            if "LD_LIBRARY_PATH" in os.environ:
                env["LD_LIBRARY_PATH"] = os.environ["LD_LIBRARY_PATH"]
            if "CUDA_VISIBLE_DEVICES" in os.environ:
                env["CUDA_VISIBLE_DEVICES"] = os.environ["CUDA_VISIBLE_DEVICES"]
            if force_cpu:
                env["CUDA_VISIBLE_DEVICES"] = ""
            proc = subprocess.Popen([sys.executable,"-I",str(Path(__file__).resolve()),"--worker",
                 str(out.resolve()),td,str(inp.resolve()),str(end)],env=env,stdin=subprocess.DEVNULL,
                 stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
            try:
                proc.wait(timeout=max(0,end-time.monotonic()))
            except subprocess.TimeoutExpired:
                raise Stop("wall_deadline") from None
            finally:
                if proc.poll() is None:
                    os.killpg(proc.pid,signal.SIGKILL)
                    proc.wait()
            require(proc.returncode == 0, "worker_aborted")
            state = readstate(out)
            require(state["reason"] == "complete", state["reason"])
            complete_state(state, rs)
            reason = "complete"
    except Stop as e:
        reason = str(e)
    except Exception as e:
        reason = "supervisor_"+type(e).__name__
    finally:
        signal.signal(signal.SIGTERM,old)
    state = readstate(out)
    state["status"] = ("complete" if reason == "complete" else "partial" if state["primary"] or state["started"] else "blocked")
    state["reason"] = reason
    state["resources"]["elapsed_seconds"] = round(time.monotonic()-t0,3)
    save(out,state)
    b = (out/"state.json").read_bytes()
    atomic(out/"receipt.json",dict(schema=1,state_sha256=sha(b),state_bytes=len(b),runner_sha256=code_sha,status=state["status"]))
    return 0 if state["status"]=="complete" else 2


def main():
    if sys.argv[1:2] == ["--worker"] and len(sys.argv)==6:
        out,tmp,inp = map(Path,sys.argv[2:5])
        result = worker(out,tmp,inp,float(sys.argv[5]))
        state = readstate(out)
        state["reason"] = result
        save(out,state)
        return 0
    if sys.argv[1:]==["--check"]:
        print(canon({"model":MODEL,"revision":REV,"cases":len(rows()),"submit":False,"sha256":sha(Path(__file__).read_bytes())}))
        return 0
    if not sys.argv[1:] and Path.cwd()==Path("/kaggle/working"):
        return supervise(Path("result236"),Path("/kaggle/input"))
    if len(sys.argv)==3 and sys.argv[1]=="--local-negative":
        # Only simulate the no-device case, even on a host where GPUs exist.
        return supervise(Path(sys.argv[2]),Path("/nonexistent-236-local-negative"),force_cpu=True)
    raise SystemExit("Local audit: --check, or --local-negative NEW_DIRECTORY. No submission interface.")


if __name__ == "__main__":
    sys.exit(main())
