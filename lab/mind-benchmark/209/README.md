# №209 · Do the four candidates actually receive the same observation?

**For the 12 public loading probes, yes at the tokenizer boundary, not proven at the inference or game boundary.** In both output modes all 96 registered native chat encodings preserved the two visible fields. The independently loaded Transformers AutoTokenizer for each exact profile produced identical IDs to the bounded adapter on all 96. No full model weights were available/supplied. All 96 candidate generation rows are explicitly **blocked before generation**. No winners, cloud authorization, closed evaluation, GPU runs, API spend or game changes.

## Scope and measurements

| Check | Observed | What this does not prove |
|---|---|---|
| 4 public tokenizers × 12 synthetic RU/UK scenarios × 2 modes | 96/96 role/user payload/token round trips; 57–130 input tokens; terminal assistant prefix plus both boundaries checked | Equal strings do not imply equal internal representations or behavior |
| Full checkpoints | 96/96 missing-weight attempts retained in 120-row independent plan. No downloads of weights. All generation timings **null** | Not latency zero or a zero quality score |
| Computational controls | Independent exact №203 rule: 2/12 valid, 10/12 errors (untagged free prose); new visible-tool rule: 9/12 valid actions proposed, 3/12 explicit abstentions | These are format outcomes, not graded decisions. The new rule takes the first visible tool and is order-dependent |
| CPU fixtures | Seeded, randomly instantiated native Qwen3 / hybrid Qwen3.5 modules; forward/generate, EOS control and safetensors save/reload. Exact token continuation on reload. Three profile/runtime combinations. See evidence/tiny*.json for timings | Synthetic tensors, reduced vocab, float32; not a comparison between learned models and not a BF16 4B memory/speed estimate |
| Templates | No observable enable_thinking switch effect on first two prefixes; last two neutralize the default open think-prefix by passing enable_thinking=False. Qwen3.5 model EOS=248044 and tokenizer turn stop=248046; explicitly supply both | No claim that unobserved models did or did not internally reason |
| Local timing | Pinned tokenizer verify+load 392–706 ms, median templating + encode/roundtrip ≈0.31 ms here. Model cold/warm unavailable, not inferred. Full millisecond traces in evidence | Linux CPU, single session; OS cache and setup differ. Not comparable to real hardware service |
| Schema interoperability | Exact №211 validation: 120 planned, 120 originals, no missing, 11 technically ok/3 abstentions, 0 scored. 30 checks incl. real wall-clock worker deadline, process death, wrong seed, independent denominator, rejected altered bytes and separately linked fallback. | No replacement enters the model score; no actual game-world events |

Atlas 04: probes include constraints, refusal, unavailable resources and delayed plans. No executed multi-step outcome was observed. Atlas 29: tests method attribution, lost/invalid output, blocked weights, and no duplicate execution into an existing output directory. No live simulation replay, private final, Windows, CI or rights determination. This is an open smoke suite, not the 192-input public benchmark. All cases and rule v209 are author-created controls; source lineage and preregistration are in manifest. No comparison outputs were viewed before protocol #230 commit 7970729f392cf278ba9b8d7a69d35356f16e79f0. Agents-A1-EOS behavior is tested at the template level only; no causal attribution to lineage.

## Reproduce (Linux CPU, separate environments; no external execution)

From this directory, with the repository containing the pinned Git objects for #208/#211/#203 (see manifest.json; fetch these from the authorized repo separately if absent):

```sh
D=$(mktemp -d)
python3 -B prepare.py "$(git rev-parse --show-toplevel)" "$D/inputs"
python3 -B check.py "$D/inputs"             # expected 0; offline, stdlib only
python3 -B check.py "$D/inputs" --negative  # expected 2: empty success
```

For real tokenization, supply an existing verified root with directories named by the exact model revision. Alternatively populate **only public tokenizer and config bytes** using `python3 -B profiles.py "$D/inputs" "$D/snap"` (network only for this optional preparation step; ≈55 MB, no checkpoints or accounts). Data are checked against independent pinned #208 file digests. Use an immutable, non-concurrently-modified local snapshot. No pickle, remote model code, or bundled LoRA is loaded. Do not publish downloaded assets.

Use Python 3.12, tokenizers==0.22.2, jinja2==3.1.6, markupsafe==3.0.3. Install from a reviewed local wheel source before running offline. Set BENCH209_INPUTS, BENCH209_SNAP and BENCH209_OUT:

```sh
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 OMP_NUM_THREADS=1
export BENCH209_INPUTS="$D/inputs" BENCH209_SNAP="$D/snap" BENCH209_OUT="$D/result"
python3 -B run.py --inputs "$BENCH209_INPUTS" --snapshots "$BENCH209_SNAP" --out "$BENCH209_OUT"
python3 -B audit.py "$BENCH209_INPUTS" "$BENCH209_OUT"
python3 -B test209.py  # 30/30; includes native role-ID, stopping and timeout controls
```

Additional optional environments (CPU torch==2.6.0; no credential or Hub model fetching). Two separate environments, not two installations over one another. 4.57.3 with safetensors==0.6.2 for Qwen3-4B-Instruct-2507; 5.8.1 with safetensors==0.8.0 for ArityFlow and both Qwen3.5-class models. Same tokenizer/Jinja pins. Execute with their individual Python interpreters:

```sh
"$PY457" -B native_reference.py "$D/inputs" "$D/snap" 4.57.3
"$PY581" -B native_reference.py "$D/inputs" "$D/snap" 5.8.1
"$PY457" -B tiny.py qwen3
"$PY581" -B tiny.py qwen3 --version 5.8.1
"$PY581" -B tiny.py qwen3_5
```

**Self-audit:** a shared 4.57.3 Qwen3 profile was wrong for ArityFlow's newer tokenizer configuration. The independent AutoTokenizer probe found the incompatibility. Split its version from the base model and added regression coverage. For Qwen3.5 relying on config EOS alone failed the verified native turn-stop test: now include the exact tokenizer EOS as well as the declared text-config stop. An all-full-attention tiny Qwen3.5 test was not representative of its cache; corrected the fixture to include linear and full attention. Deliberately damaged input hashes, duplicated records, fallback mislinks, mode substitutions and hidden fields do not pass. No test criteria reduced.

## Downstream boundary

- **№210**: `handoff.json`, plan, observed attempts, runtime and traces; explicit before-call blockers and null inference times. This is not an operator receipt or admission. Do not submit it automatically.
- **№228**: join by exact revision + actor + mode + seed + case; first compare capability availability, not quality from synthetic failures or rules. `attempts.jsonl` distinguishes technical status from any later evaluation.
- **Optional local full-model path**: runner takes a single exact `--local-verified-revision` and a separately supplied, authorized stable local snapshot. Public allowlisted data files and indexed safetensors shards must pass #208 hashes before any load. Requires enough CPU RAM for **at least** a full BF16 checkpoint plus loader overhead, separate exact package version and explicit approval for that machine. No automatic download, attachment of experimental adapters or CPU→GPU fallback. Greedy 96-token cap, 2,048-token context budget, hard 60-second load/generation deadlines; length-capped responses remain invalid. Timeouts terminate the worker rather than retrying the same call. Only a caller-controlled synthetic public suite is supported. This full checkpoint path is **not certified** on any of the four candidates.
- Free mode asks for natural wording (valid free prose may be preserved as raw but is not silently credited as a four-field answer); structured mode asks for exact JSON and checks it: prompt-constrained, **not** grammar-constrained decoding. In both modes the world view is the same. The content is never executed. No repairs; ambiguous reasoning-tagged text is withheld rather than logged. There is no automatic fallback in this benchmark. A separate fixture tests a linked rule response without laundering the original failure.
- Rollback: discard this isolated draft or remove lab/mind-benchmark/209 only. No workflows, dependencies of the game, providers, accounts, or saves changed.
