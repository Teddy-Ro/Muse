import json
import random
import resource
import sqlite3
import sys
import time
from tempfile import TemporaryDirectory

from engine import WEIGHTS, config, rank
from library import SCHEMA

rnd = random.Random(9)


def row(i):
    m = {
        "model": "sound",
        "cohort": "base",
        "vector": [round(rnd.gauss(0, 1), 4) for _ in range(58)],
        "cf": [round(rnd.gauss(0, 1), 4) for _ in range(32)],
        "genre": "rock",
    }
    return (f"Artist {i % 800}", str(i), json.dumps(m), i < 20, "test" if i % 5 == 0 else "")


with TemporaryDirectory() as path:
    db = sqlite3.connect(path + "/db")
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 10000
    db.executemany(
        "insert into tracks(artist,title,meta,liked,path,origin) values(?,?,?,?,?,'import')",
        (row(i) for i in range(n)),
    )
    db.commit()
    for audio in (True, False):
        start = time.perf_counter()
        output, stats = rank(db, config({"explore": 0}), audio, set(), [], [(10, 0.5)], 30, WEIGHTS)
        print(
            n,
            audio,
            round(time.perf_counter() - start, 3),
            round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
            [x["id"] for x in output][:6],
            flush=True,
        )
    db.close()
