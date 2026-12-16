"""Run unchanged on the original Desktop and on an OFF build."""
import json
from tempfile import TemporaryDirectory
from desktop import desktop

for seed in range(140001, 140004):
    with TemporaryDirectory() as profile, desktop(profile, enabled=False) as game:
        world = game.start(seed)
        before = game.state()
        products = [change for ev in game.call('/api/events')['events']
                    if ev['payload'].get('cause') == 'startup'
                    for _, change in ev['payload']['effects'] if change['type'] == 'add_product']
        assert len(products) >= 2 and not any('stock' in p for p in products)
        game.call('/api/stores?world_id='+world, status=404)
        assert game.state() == before
        elapsed = game.step()
        print(json.dumps(dict(seed=seed, products=len(products), api=404, before=before,
                              after=game.state(), run_ms=elapsed, peak_kib=game.rss())))
