# Preregistered local checks (211)

Pinned base ec87e991a1eea0d04b30a68d1bf1c935b4bc95c3. Before new comparative outputs: freeze shape, limits and trust boundary. No new model calls. A locally supplied immutable manifest digest from a separate Git checkout is the trust anchor; never take an expected digest from the report being validated. Separately pin plan and observations before generation. Manifest provides transport checks, not a signature or evidence of independence.

1. Corrupt the independent plan/attempt join, null success or transport digest: expect nonzero; original synthetic fixture valid with denominator two, one primary success, one missing (not two successes).
2. Repeat byte-identically. Record original and fallback separately; never replace failed primary. Repair after a partial log only by restoring an intact file; do not silently skip its tail.
3. Exercise actual historical artifacts at #203/#204/#207 pinned SHAs. Preserve exact input fingerprints, producer, invocation, seed and old source output/limitations; imported records are historical regression views, not fresh v2 trials. Include isolated fixture tests and identify unavailable production paths.
4. Cap each input file at 8 MiB, max 20,000 rows per file, no external calls, no weights. Check edge cases before publication, rerun on clean published bytes. Fields not representable fail closed; report missing evidence and limitations. Atlas 29 (evidence integrity) and 30 (bounded reading, crash detection) only.
