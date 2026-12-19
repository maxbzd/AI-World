# Phase 1: open examination-control audit

Audited source: [Draft #211](https://github.com/maxbzd/AI-World/pull/211) at `56d58d34ff655d54f98fd335b2e09c0e6cdbbb7b`. This was **not** a live exam, access attempt, privacy penetration test, private evaluation or approval to create one. Reviewed the three open files only; compared the two executed Python blobs against the pinned GitHub blobs. All execution used the source's explicitly public artificial marker fixture, in a new local directory; tests and generated files never represented real residents or actual exam material.

## Passed in the initial revision

`python3 -B -m unittest -v test_control test_exam_audit`: **14 source tests, 6 independent assertions**. Independent assertions use the audited source's transparent marker-fixture constructor, but choose their own inputs and expected values.

- Public inventory checks source pins even if an amended public descriptor receives a new sheet digest. Covered mandatory byte SHA and Git revision negative controls, exact expected old selectors, bounded list matching and hard-pin substitution only in the test process.
- Changing a UK rubric changes the private prepare commitment. Case/answer rubric and source sheet are included in the seal; freeze HMAC additionally binds two complete all-distinct ballots. Genuine independently authenticated signatures, chain of custody, reproducible timestamp and authentication remain external obligations.
- A shared canonical family or identical four-dimensional causal pattern rejects a renamed root. A lexical near match and uncertain manual adjudication are separately caught. The automatic checks cannot establish semantic disjointness: systematic paraphrases and merely relabeled taxonomy require both reviewers; earlier open benchmarking already showed functional similarity can persist after removing names.
- An eligible fully graded marker panel prints only an overall decile and outcome; an incomplete panel discloses the single outcome `incomplete`, not its grade distribution; ordinary errors print a fixed generic outcome with no raw text. Prepare and freeze outputs are *custodian-side only*, and must never be copied into CI, logs or chatbot transcripts. No assessment of the richer evaluation harness or of authorized human access is implied.

## Finding and gate

The initial revision checks `model_sha256` and `policy_sha256` for formatting only during `retired-summary`; these fields are read from the same mutable grading record as the outcomes. The trusted external release-list digest binds the sources, **not** the final model or grading policy. The README correctly requires external verification, but the program does not assure selection integrity or protect against operator substitution. Independent acceptance of a publication gate requires pre-registration of the frozen grading policy and model selection rule, plus a separate externally supplied record pinning the resulting model and policy to the frozen commitment; a discrepancy must be rejected before any score band or retirement lock.

Even after that change: a local UID, readable-by-owner bits, declared role aliases, signed digest, fixed report template or synthetic success cannot prove actual isolation of trainer and custodian, denies on logs/backups or authenticity of two ballots. No real keys, cases, accounts, storage permissions, GPU, cloud or payment were involved. Treat the real exam as **blocked until separately observed authorized custody**. Story phase uses a different, public dataset and the frozen sample plan in [PREREG.md](PREREG.md).
