"""Post hoc follow-up, not a 64-day redefinition of the main cohort."""
import json

from run import run

# All four linked appointments in C not yet due at day 60. Compare only
# these chains, never count new invitations opened during the extension.
PENDING = ((65104, "3.1"), (65110, "4.2"), (65113, "10.1"), (65115, "10.1"))


def main():
    if not __debug__:
        raise SystemExit("Assertions must remain enabled.")
    for seed, key in PENDING:
        initial = run(seed, "scoped", 12, 60, 0)
        extended = run(seed, "scoped", 12, 64, 60)
        before = initial["traces"][key]
        after = extended["traces"][key]
        assert before[-1][0] == "confirm" and before[-1][-1] > 60 * 1440
        assert after[:-1] == before
        assert after[-1][0] in ("met", "missed") and after[-1][3] == before[-1][-1]
        print(json.dumps(dict(seed=seed, key=key, version=before[-1][-2],
                              day60_log=initial["log"], day64_log=extended["log"],
                              outcome=after[-1]), sort_keys=True))


if __name__ == "__main__":
    main()
