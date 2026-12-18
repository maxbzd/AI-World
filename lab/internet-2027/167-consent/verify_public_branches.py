"""Check saved pointers across two public branches and ordinary restarts.

All authored material and worlds are disposable fixtures. No network service other
than the R6 server bound to loopback; no existing game saves opened or modified.
"""
import argparse
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('root', 'stock', 'server'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--seed', type=int, default=716711)
    args = parser.parse_args()
    root, stock, server = (p.resolve(strict=True) for p in (args.root, args.stock, args.server))
    if not __debug__:
        sys.exit('Run without python -O; this test uses assertions.')
    sys.path.insert(0, str(root / 'lab/internet-2027/167-consent'))
    from campaign import SURFACES, cli, host, snapshot
    os.chdir(root)  # R6 city packs are relative to the repository root.
    routes = tuple(SURFACES)
    assert set(routes) == {'link', 'collection', 'archive', 'export', 'cache', 'history', 'reuse'}

    def rows(db):
        with sqlite3.connect(db) as cx:
            return cx.execute('select seq,t,kind,subject,payload from events order by seq').fetchall()

    def publish(c, request, expected, marker):
        world = c.state(True)['world']
        return c.write(dict(world=world, expected=expected, request_id=request, change=dict(
            op='publish', text=marker, policy=dict(audience='public', expires=None, reuse=True))))['link']

    with tempfile.TemporaryDirectory(prefix='fictional-r6-branches-') as td:
        base, live, trunk, a, b = (Path(td) / n for n in ('base.db','live.db','trunk.db','a.db','b.db'))
        cli(stock, 'new', '--db', base, '--residents', 12, '--seed', args.seed)
        cli(stock, 'run', '--db', base, '--days', 1, '--mind', 'mock')
        original = rows(base)
        snapshot(base, live)
        inode = live.stat().st_ino
        parent_text = 'Общая открытая запись'
        with host(server, live) as c:
            common = publish(c, 'head', 0, parent_text)
        snapshot(live, trunk)

        def branch(path, text):
            snapshot(trunk, live)  # SQLite online backup into the existing target file.
            assert live.stat().st_ino == inode
            with host(server, live) as c:
                state = c.state()
                assert state['links'] == [common] and state['now'] == 1440
                pointer = publish(c, 'publish-one', 1, text)
            # No file operation between these two host sessions.
            with host(server, live) as restarted:
                for surface in routes:
                    assert restarted.read(pointer, surface)['text'] == text
            snapshot(live, path)
            return pointer

        marker_a, marker_b = 'Открытая афиша А: сад.', 'Открытая афиша Б: мост.'
        left, right = branch(a, marker_a), branch(b, marker_b)
        assert (left['world'], left['id'], left['version']) == (right['world'], 2, 2)
        assert (right['id'], right['version']) == (2, 2) and left['stamp'] != right['stamp']
        for saved, current, other, marker in ((a, left, right, marker_a), (b, right, left, marker_b)):
            snapshot(saved, live)
            assert live.stat().st_ino == inode
            before = rows(saved)
            with host(server, live) as c:
                state = c.state()
                assert state['links'] == [common, current] and state['now'] == 1440
                for surface in routes:
                    assert c.read(common, surface)['text'] == parent_text
                    assert c.read(current, surface)['text'] == marker
                    denial = str(c.read(other, surface, status=404))
                    assert marker_a not in denial and marker_b not in denial
            assert rows(live) == before and before[:len(original)] == original
            assert len(before) == len(original) + 2 and rows(base) == original
        n = 2 * len(routes)
        print(json.dumps(dict(seed=args.seed, minute=1440, id=2, version=2, same_inode=True,
                              restarts_ok=n, common_ok=n, current_ok=n, stale_404=n,
                              source_rows=len(original), branch_rows=len(before), journals_unchanged=True)))


if __name__ == '__main__':
    main()
