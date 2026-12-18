# Re-audit: open custody protocol v2

**Conditional offline acceptance** of [Draft #211](https://github.com/maxbzd/AI-World/pull/211) exactly at `ef80b7fd1bbe23d7c2705f4c73b8455784292135`. This accepts the executable procedure on public sentinels, not anyone's real custody role or any reporting/launch permission.

The reported v1 gap ([initial finding](EXAM_INITIAL.md)) is fixed. The frozen commitment now binds an independently approved evaluation plan (policy and selection rule). A separate selection desk pin is matched against the chosen candidate's record before any evaluation release and written to a one-time lock. A reporting pin from the separate grading desk binds the entire summary input including all verdicts. The two records must agree with the frozen plan, selection lock, candidate digest and commitment; invalid or premature requests do not make a retirement lock or disclose a numeric band.

## Evidence and reproduction

Retrieved the two public Python files from the exact audited commit and independently checked Git blob IDs: `control.py` = `939df07702ccff33f93e9da9dd450532a72fb33f`, `test_control.py` = `28e0499f7e0042b40e32e8856118923d51b32ac2`. In a clean, disposable local directory holding nothing but those files and [test_exam_audit.py](test_exam_audit.py), run:

```sh
python3 -B -m unittest -v test_control test_exam_audit
```

**31/31 passed:** 22 upstream marker tests + 9 reviewer-authored assertions using the open marker-fixture constructor. Extra controls check non-interchangeable approvals, unregistered selection, rejection of a changed policy before freeze, strict public source byte/revision pins, mutation of the UK rubric, scope of the report with missingness, presence of functional near-twins under renamed families, generic failure output, and no marker/custody identifiers in the final aggregate. No independently defined content item was used. No real exam, machine identities, ACLs, backups, logs, closed cases, keys, private grades, network/model calls, integration, GPU or costs; **$0**.

## Not accepted

Hashes are comparisons against pins, not signatures, dates, or proof of the people/accounts presenting them. A legitimate independent custodian, authenticated reviewers, genuinely isolated principals and storage, denied-access tests for metadata and backups, source coverage review, authentic timestamps and complete independent grading remain external prerequisites. Automatic canonicalization cannot recognize arbitrary paraphrase or make a shared causal policy independent. The real holdout must remain blocked until those prerequisites are independently observed; do not share even test markers from a real vault or put actual contents in Git or chat.
