"""Offline diagnostics. All worlds are temporary; use only generated saves."""
import contextlib, json, os, socket, sqlite3, subprocess, sys, tempfile, time
import urllib.request
from pathlib import Path


@contextlib.contextmanager
def desktop(binary, data, port=0, home=None):
    if not port:
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
    url = f'http://127.0.0.1:{port}'
    env = dict(os.environ, AIWORLD_HOME=str(home or Path.cwd()), AIWORLD_SOCIAL='OFF')
    app = subprocess.Popen([binary, '--no-browser', '--data', data, '--port', str(port)],
                           env=env, stdout=subprocess.DEVNULL)
    try:
        for _ in range(120):
            if app.poll() is not None:
                raise RuntimeError('Desktop failed to start')
            try:
                request(url, '/app/api/state')
                break
            except OSError:
                time.sleep(.1)
        else:
            raise TimeoutError('Desktop not ready')
        yield url
    finally:
        app.terminate()
        app.wait(timeout=10)


def request(url, path, **args):
    payload = json.dumps(args).encode() if args else None
    r = urllib.request.Request(url + path, data=payload,
                               headers={'Content-Type':'application/json', 'X-AIWorld':'1'})
    with urllib.request.urlopen(r, timeout=90) as response:
        return json.load(response)


def summary(db):
    import hashlib
    with contextlib.closing(sqlite3.connect(db.as_uri() + '?mode=ro', uri=True)) as conn:
        rows = conn.execute('SELECT seq,t,kind,subject,payload FROM events ORDER BY seq')
        posts, messages, total, digest = [], 0, 0, hashlib.sha256()
        for seq,t,kind,subject,payload in rows:
            digest.update(repr((seq,t,kind,subject,payload)).encode())
            total += 1
            if kind != 'action_resolved':
                continue
            for a in json.loads(payload)['actions']:
                for actor, effect in a.get('effects', []):
                    if effect['type'] == 'message':
                        messages += 1
                    if effect['type'] == 'post':
                        posts.append((actor, effect['topic']))
        return dict(events=total, posts=len(posts), authors=len(set(a for a,_ in posts)),
                    pairs=len(set(posts)), messages=messages, journal=digest.hexdigest())


def run(url, seed):
    fresh = request(url,'/app/api/worlds',name=f'Город {seed}',seed=seed,residents=60)
    assert fresh['opened'], fresh
    t = time.perf_counter()
    request(url, '/api/run', days=30)
    spent = time.perf_counter()-t
    world = request(url,'/api/world')
    assert world['world_id'] == fresh['id']
    return world, round(spent,3)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as data, desktop(sys.argv[1],data) as url:
        w, spent = run(url,int(sys.argv[2]))
        files = [p for p in Path(data).rglob('*') if p.suffix in ['.db','.sqlite']]
        assert len(files) == 1, files
        print(json.dumps(dict(seed=w['seed'], date=w['date'], snapshot_posts=len(w['posts']),
                              digest=w['digest'], seconds=spent, **summary(files[0]))))
