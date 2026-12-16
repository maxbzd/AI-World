"""Compare a stock game, an old save reopened in the wired engine, and default OFF."""
import argparse
import hashlib
import json
import sqlite3
import subprocess
import tempfile
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument("stock", type=Path)
p.add_argument("wired", type=Path)
p.add_argument("--seed", type=int, default=86001)
a = p.parse_args()


def game(binary, db, verb, *args):
    subprocess.run([str(binary.resolve()), verb, "--db", str(db), *map(str,args)], check=True,
                   stdout=subprocess.DEVNULL)


def digest(path):
    db = sqlite3.connect(path)
    try:
        rows = db.execute("SELECT * FROM events ORDER BY seq").fetchall()
        assert not any(x[2] == "app_market" for x in rows)
        return len(rows), hashlib.sha256(json.dumps(rows).encode()).hexdigest()
    finally:
        db.close()


with tempfile.TemporaryDirectory(prefix="off86-") as tmp:
    stock, wired, old = (Path(tmp)/name for name in ("stock.db","off.db","old.db"))
    for binary, db in ((a.stock, stock),(a.wired,wired)):
        game(binary,db,"new","--seed",a.seed,"--residents",32)
        game(binary,db,"run","--days",70)
    assert digest(stock)==digest(wired)
    print(a.seed, "70 days", *digest(stock))
    src,dst = sqlite3.connect(stock),sqlite3.connect(old)
    src.backup(dst)
    src.close()
    dst.close()
    game(a.wired,old,"report")
    assert digest(old)==digest(stock)
    for binary,db in ((a.stock,stock),(a.wired,old)):
        game(binary,db,"run","--days",7)
    assert digest(old)==digest(stock)
    print(a.seed, "old save +7", *digest(old))
