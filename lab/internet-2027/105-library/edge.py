"""Independent Desktop boundary cases, not calls against a player's profile."""
import json
from pathlib import Path
import sys
import tempfile

from check import Library
from desktop import desktop


def run(binary, seed):
    with tempfile.TemporaryDirectory() as directory:
        profile = Path(directory)
        with desktop(binary, profile, True) as host:
            world = host.make(seed)
            api = Library(host, world)
            a, b = [person["id"] for person in api.read()["people"]][:2]
            api.enter(a)
            # Exact full quota, including Cyrillic measured as UTF-8 bytes.
            melody = dict(previous=None, title="A", note="Я" * 147,
                          permit="private", item=dict(format="melody", notes="12345671"))
            first = api.act("save", **melody)["result"]
            second = api.make("save", **dict(melody, note="", title="B",
                                            item=dict(format="melody", notes="12545671")))
            api.apply(second)
            quota = api.read()["quota"]
            assert quota["used"] == 2 * 8044 + 2 + 147 * 2 == 16384
            assert quota["free"] == 0 and quota["versions_left"] == 126
            api.act("save", "full", **dict(melody, note="", title="C"))
            api.apply(second, "replayed")
            assert api.read()["quota"] == quota
            assert api.enter(b)["quota"]["used"] == 0
            assert api.open(first) is None
            assert api.media(first) is None

            # Two different real BMPs: empirical comparison of "latest"
            # versus a pinned version, before and after revocation.
            painting = dict(previous=None, title="T", note="", permit="reuse",
                            item=dict(format="drawing", pixels="15" * 48))
            old = api.act("save", **painting)["result"]
            new = api.act("save", **dict(painting, previous=old,
                           item=dict(format="drawing", pixels="51" * 48)))["result"]
            assert old["id"] == new["id"] and new["version"] == 2
            source = api.media(old)
            assert len(source["bytes"]) == 342 and source != api.media(new)
            api.enter(a)
            board = api.act("album", title="Private")["event_refs"][0]
            api.act("pin", album=board, target=old)
            api.act("cover", album=board, target=old)
            target = api.act("album", title="Target")["event_refs"][0]
            api.act("pin", album=target, target=old)
            api.act("transfer", "conflict", album=board, to=target, target=old)
            assert api.read()["albums"][0]["cover"] == old
            assert api.read()["quota"] == quota
            api.enter(b)
            api.act("withdraw", target=new)
            api.enter(a)
            assert all(not x["items"] and not x["cover"] for x in api.read()["albums"])
            assert api.media(old) is None and api.media(new) is None

        with desktop(binary, profile, True) as host:
            host.api(f"/app/api/worlds/{world}/open", {})
            api = Library(host, world)
            api.n = 1000
            assert api.enter(a)["quota"] == quota
            assert api.open(old) is None
            api.enter(b)
            api.act("access", target=old, permit="view")
            assert not any(x["items"] for x in api.enter(a)["albums"])
            assert api.media(old) == source
            api.enter(b)
            api.act("access", target=old, permit="reuse")
            restored = api.enter(a)
            assert all([p["target"] for p in x["items"]] == [old] for x in restored["albums"])
            assert restored["albums"][0]["cover"] == old
            assert api.media(old) == source and api.media(new) is None
            print(json.dumps(dict(seed=seed, full=quota["used"], replay_no_extra=True,
                                  latest_differs=True, rejected_transfer_unchanged=True,
                                  hidden_after_restart=True, restored_pins=2,
                                  last_revision=restored["revision"])), flush=True)


if __name__ == "__main__":
    for value in sys.argv[2:]:
        run(sys.argv[1], int(value))
