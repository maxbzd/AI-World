"""Offline validation for the agreed artifact_manifest.json v1. Never loads a model."""
import hashlib
import json
import math
import os
import re
import stat
import struct
from pathlib import Path

MiB = 1 << 20
WEIGHTS, CONFIG, METRICS, MANIFEST = ("adapter_model.safetensors", "adapter_config.json",
                                     "metrics.json", "artifact_manifest.json")
CAPS = {WEIGHTS: 256 * MiB, CONFIG: 64 * 1024, METRICS: MiB, MANIFEST: 64 * 1024}
PROVENANCE = "storage_provenance.json"


class Blocked(ValueError):
    """Safe reason code; never echo input, paths, tokens or provider error text."""


def need(ok, code):
    if not ok:
        raise Blocked(code)


def require_keys(obj, keys):
    need(isinstance(obj, dict) and set(obj) == set(keys), "schema")


def integer(v, lo, hi):
    return type(v) is int and lo <= v <= hi


def full(v, regex):
    return type(v) is str and re.fullmatch(regex, v, flags=re.ASCII) is not None


def digest(data):
    return hashlib.sha256(data).hexdigest()


def oid(v):
    return full(v, "[a-f0-9]{40}")


def h256(v):
    return full(v, "[a-f0-9]{64}")


def repo_id(value):
    return full(value, r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,95}/[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}") and (
        ".." not in value and "--" not in value and not value.endswith((".", ".git")))


def decode(data):
    def unique(pairs):
        result = dict(pairs)
        need(len(pairs) == len(result), "duplicate_key")
        return result
    def bad_constant(_):
        raise Blocked("non_finite_json")
    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=unique, parse_constant=bad_constant)
    except (ValueError, UnicodeError, RecursionError) as exc:
        if isinstance(exc, Blocked):
            raise
        raise Blocked("invalid_json") from None


def canonical(obj):
    return (json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def read_named(root, name, cap):
    # Fixed names, no symlink/FIFO following; byte buffer read once then hashed and committed.
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=root)
    with os.fdopen(fd, "rb") as f:
        st = os.fstat(f.fileno())
        need(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and 0 < st.st_size <= cap, "file_size_or_type")
        data = f.read(cap + 1)
        need(len(data) == st.st_size, "file_changed")
        return data


def check_tensors(data, cfg):
    need(8 < len(data) <= CAPS[WEIGHTS], "tensor_size")
    n, = struct.unpack_from("<Q", data)
    need(2 <= n <= MiB and n + 8 < len(data) and n % 8 == 0, "tensor_header")
    header = decode(data[8:8+n])
    need(isinstance(header, dict) and 2 <= len(header) <= 8193, "tensor_count")
    if "__metadata__" in header:
        need(header.pop("__metadata__") == {"format": "pt"}, "tensor_metadata")
    ranges, pairs = [], {}
    for name, item in header.items():
        match = re.fullmatch(r"(?:base_model\.model\.)?model\.layers\.(0|[1-9][0-9]{0,2})\."
                             r"(self_attn|mlp)\.(q_proj|k_proj|v_proj|o_proj|up_proj|down_proj|gate_proj)"
                             r"\.lora_([AB])\.weight", name, flags=re.ASCII)
        need(match is not None, "not_lora_tensor")
        layer, block, target, side = match.groups()
        need((block == "self_attn") == (target in ("q_proj", "k_proj", "v_proj", "o_proj"))
             and target in cfg["target_modules"], "tensor_target")
        require_keys(item, ("dtype", "shape", "data_offsets"))
        sizes = {"F32": 4, "F16": 2, "BF16": 2}
        dtype = item["dtype"]
        need(type(dtype) is str and dtype in sizes, "tensor_dtype")
        shape, offsets = item["shape"], item["data_offsets"]
        need(isinstance(shape, list) and len(shape) == 2 and all(integer(v, 1, 131072) for v in shape)
             and shape[0 if side == "A" else 1] == cfg["r"], "tensor_shape")
        need(isinstance(offsets, list) and len(offsets) == 2 and
             all(integer(v, 0, len(data)-8-n) for v in offsets) and
             offsets[1]-offsets[0] == math.prod(shape)*sizes[dtype], "tensor_offsets")
        ranges.append(tuple(offsets))
        pair = pairs.setdefault((layer, block, target), {})
        need(side not in pair, "tensor_alias")
        pair[side] = dtype
    ends = 0
    for a, b in sorted(ranges):
        need(a == ends, "tensor_hole_or_overlap")
        ends = b
    need(ends == len(data)-8-n and pairs and
         all(set(p) == {"A", "B"} and p["A"] == p["B"] for p in pairs.values()) and
         {k[2] for k in pairs} == set(cfg["target_modules"]), "tensor_pair_or_tail")


def safe_config(raw, base):
    cfg = decode(raw)
    need(isinstance(cfg, dict), "config")
    # Reject unrecognized non-default functionality rather than silently changing model semantics.
    keep = {"base_model_name_or_path", "revision", "peft_type", "task_type", "r",
            "lora_alpha", "lora_dropout", "bias", "target_modules", "inference_mode"}
    defaults = {"auto_mapping": None, "modules_to_save": None, "rank_pattern": {},
                "alpha_pattern": {}, "layers_pattern": None, "layers_to_transform": None,
                "fan_in_fan_out": False, "use_dora": False, "use_rslora": False,
                "init_lora_weights": True, "loftq_config": {}, "exclude_modules": None,
                "megatron_config": None, "megatron_core": "megatron.core", "layer_replication": None,
                "eva_config": None, "corda_config": None, "trainable_token_indices": None,
                "lora_bias": False, "target_parameters": None, "qalora_group_size": 16,
                "use_qalora": False, "ensure_weight_tying": False, "alora_invocation_tokens": None,
                "arrow_config": None, "use_bdlora": None}
    for key in set(cfg) - keep:
        need(key in defaults and type(cfg[key]) is type(defaults[key]) and
             cfg[key] == defaults[key], "unsupported_config")
    need(cfg.get("base_model_name_or_path") == base["repo_id"] and
         cfg.get("revision") in (None, base["revision"]), "config_base")
    need(cfg.get("peft_type") == "LORA" and cfg.get("task_type") == "CAUSAL_LM" and
         cfg.get("bias") == "none" and cfg.get("inference_mode") is True, "config_kind")
    need(integer(cfg.get("r"), 1, 256) and integer(cfg.get("lora_alpha"), 1, 65536)
         and type(cfg.get("lora_dropout")) in (int, float) and 0 <= cfg["lora_dropout"] < 1, "config_hyper")
    tg = cfg.get("target_modules")
    allowed = {"q_proj", "k_proj", "v_proj", "o_proj", "up_proj", "down_proj", "gate_proj"}
    need(type(tg) is list and 1 <= len(tg) <= 7 and all(type(t) is str and t in allowed for t in tg)
         and len(set(tg)) == len(tg), "config_targets")
    out = {k: cfg[k] for k in sorted(keep) if k in cfg}
    out.update(revision=base["revision"], target_modules=sorted(tg))
    return out


def check_measurements(m, metrics, require_real):
    need(isinstance(metrics, dict), "metrics_json")
    state = m["measurements"]
    markers = {"synthetic_transport_fixture": True, "training_was_not_run": True}
    if state == {"status":"synthetic_fixture","cost_status":"not_measured"}:
        need(metrics == markers, "inconsistent_fixture_metrics")
        need(not require_real, "not_a_verified_training_run")
        return
    need(state == {"status":"verified_local_run","cost_status":"provider_unverified"} and
         full(m["run_id"], "lora-[a-f0-9]{24}") and not (set(markers) & metrics.keys()),
         "not_a_verified_training_run")
    probe = metrics.get("probe_linf")
    need(metrics.get("scope") == "paired_development_only" and
         integer(metrics.get("optimizer_steps"), 1, 4096) and
         type(probe) in (int,float) and 0 < probe and
         (type(probe) is int or math.isfinite(probe)) and
         metrics.get("provider_billing_measured") is False and
         metrics.get("baseline") == metrics.get("disabled") and
         metrics.get("tuned") == metrics.get("reloaded") and
         all(isinstance(metrics.get(k), dict) and h256(metrics[k].get("score_sha256"))
             for k in ("baseline", "disabled", "tuned", "reloaded")), "contradictory_training_metrics")
    # Local consistency only. Provenance, paid status and actual execution need independent authorization.


def prepare(directory, manifest_sha256, *, verified_run_required=False):
    need(h256(manifest_sha256), "independent_manifest_pin_required")
    fd = os.open(Path(directory), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        need(set(os.listdir(fd)) == set(CAPS), "bundle_members")
        manifest = read_named(fd, MANIFEST, CAPS[MANIFEST])
        need(digest(manifest) == manifest_sha256, "manifest_pin")
        m = decode(manifest)
        require_keys(m, ("schema_version", "run_id", "base_model", "data", "code_sha", "recipe_sha256",
                         "adapter_type", "measurements", "files"))
        need(integer(m["schema_version"], 1, 1) and full(m["run_id"], "[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}"),
             "manifest_version_or_id")
        base, d = m["base_model"], m["data"]
        require_keys(base, ("repo_id", "revision"))
        require_keys(d, ("train_sha256", "validation_sha256"))
        need(repo_id(base["repo_id"]) and oid(base["revision"]) and oid(m["code_sha"]) and
             all(h256(v) for v in d.values()) and d["train_sha256"] != d["validation_sha256"] and
             h256(m["recipe_sha256"]) and m["adapter_type"] in ("lora", "qlora"), "provenance")
        require_keys(m["measurements"], ("status", "cost_status"))
        need(all(full(s, "[a-zA-Z0-9_-]{1,64}") for s in m["measurements"].values()), "measurement_tokens")
        need(isinstance(m["files"], list) and len(m["files"]) == 3, "file_list")
        allowed = {CONFIG, METRICS, WEIGHTS}
        data, hashes = {}, {}
        for item in m["files"]:
            require_keys(item, ("name", "size_bytes", "sha256"))
            name = item["name"]
            need(isinstance(name, str) and name in allowed and name not in hashes, "file_set")
            need(integer(item["size_bytes"], 1, CAPS[name]) and h256(item["sha256"]), "file_descriptor")
            b = read_named(fd, name, item["size_bytes"])
            need(len(b) == item["size_bytes"] and digest(b) == item["sha256"], "file_digest")
            hashes[name] = item["sha256"]
            if name != METRICS:
                data[name] = b
            else:
                check_measurements(m, decode(b), verified_run_required)
        cfg = safe_config(data[CONFIG], base)
        check_tensors(data[WEIGHTS], cfg)
        data[CONFIG] = canonical(cfg)
        # Original metrics/config/manifest can contain private content. Store hashes, not their contents.
        provenance = {k: m[k] for k in ("base_model", "data", "code_sha", "recipe_sha256", "adapter_type")}
        provenance.update(schema_version=1, input_manifest_sha256=manifest_sha256, input_file_sha256=hashes,
                          run_id_sha256=digest(m["run_id"].encode()),
                          stored_files={k: {"sha256": digest(v), "size_bytes": len(v)} for k,v in data.items()})
        data[PROVENANCE] = canonical(provenance)
        return data
    finally:
        os.close(fd)
