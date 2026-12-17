# №206 · Independent audit, AI World Mind

**Decisions:** the pinned notebook can reproduce a local zero-cost CPU smoke with synthetic inputs. Do **not** authorize unattended cloud execution, accept real training results, replace rules or enable models in the game. No validated 4B/8B generation, adapter utility or GPU/server quota measurement exists. No monetary charge, cloud submission or GPU time. These decisions are separate.

**Target:** Draft PR #143 at 3ea7ee13f0ee1651f95268ff6c7475030a2e990a, notebook lab/mind-free/202/AI-World-Mind.ipynb, SHA-256 eb99fe4a87d6d83af7b8e4ad1e66eb4f6365a031bf3c8c36065d7aa48037aa00. See audit.py for all five inbound SHAs (#143/146/145/147/144). Base ai/mind-free-pilot at 7f52067868f66684344427d2b84f7f0b0e8907f9 (game: 5f3e190d7498f94ad6a0635a7e2181822f46b224). No game or workflow changes. To roll back, discard this isolated lab branch/PR; without a separate admission and authorized operator, do not run the pilot.

| Test of pinned artifacts | Observed |
|---|---|
| Exact rebuild; actual Linux in-process IPython kernel | passed; two runs on the same directory, one row for each of three cases |
| Separate cell runner in empty dirs, socket connection disabled, owner environment omitted | no connect attempts; three rules smoke rows, identical on rerun; no model calls |
| No GPU/offline baseline / baseline8 / train | 4B: blocked no_gpu, 16/32 rows (only rules); 8B: missing pinned bitsandbytes, 16/32; train: blocked no_gpu, 0/24. Absent model results are not successes; no model latency exists |
| Local tests, offline CPU | #202 29, #203 23, #204 16, #205 15, original #207 39: all 122 passed. E.g., damaged archive/model, no spurious report, wrong snapshot, no test use for training, deadline/quota, receipt/job mismatch. New blind-sheet helper: 3/3 |
| Independent report controls on #207 at 414b78909a92be0dc4cfa7fcf4e21de2f53c41a0 | authentic smoke parses; duplicate rejected; wrong run rejected; missing output with 'ok' incorrectly counted. Matching file hashes check transport integrity, not validity of a result. It does not grant launch permission. Sent back to #207; do not accept this parser as proof of completion |
| New paired RU/UK probes | 4 families, 8 narrative inputs; as preregistered, 8/8 rules calls errored on the missing structured goal label. Four occupations, two languages; 0/8 valid answers, not 8 failed model generations. 4B/adapter never run; 0 matched triples. Refusal, creativity and style effects are **not estimable** |
| Prior controls vs independent cases | Format of #203 intentionally uses labelled structured facts; these probes test narrative input coverage, not causal relative intelligence. Error/latency for all rules attempts and counts of absent rows are in evidence.json. Both model arms non-run on all eight. No blind human ratings collected |

**Reproduce.** The first commit 54c999753199c64a37893a0a7a39dc391953a07c froze cases + scoring before individual answers inspected (SHA-256 in prereg.sha256). Exact-byte overlap with train rejected. This does not certify semantic uniqueness or permanent secrecy; do not train on the public probes. CHECKLIST.md covers review scope, dependency, network and file boundaries and prospective blinded scoring. A smoke report from #207 is not a training report or a deployment decision.

On a trusted local Linux checkout, fetch the five pinned input commits from maxbzd/AI-World shown in audit.py, materializing all lab blobs if using partial clone. Have local environments for CPU versions in #204/requirements.txt, and nbformat==5.10.4 / ipykernel==6.29.5. Batch script uses Git object reads, local temp directories, no automatic installs, and only that interpreter. No weights/owner accounts required.

    cd lab/mind-free/206
    ML_PYTHON=/path/to/cpu-venv/bin/python KERNEL_PYTHON=/path/to/qa-venv/bin/python bash repeat.sh --output /tmp/206-evidence.json

This is not authorization to invoke Kaggle/Colab/Modal or publish weights. Linux CPU independently checked; Windows, physical GPU, provider privacy, service-side deadlines and a useful real adapter remain unverified. CI status is not equivalent to these local checks.
