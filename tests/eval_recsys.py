"""Offline RecSys v1 vs v2 benchmark on a READ-ONLY temp copy of data/wave.db.

Evaluates Playlist Continuation Holdout on all thematic playlists (excluding
'My Favorites', size >= 5): hides 20% of each playlist's tracks, uses 80% as
seed, and measures Recall@30, NDCG@30, HitRate@30, Coverage, and Latency.

Usage:
    PYTHONPATH=. .venv/bin/python tests/eval_recsys.py
"""

from __future__ import annotations

import math
import random
import shutil
import sqlite3
import sys
import tempfile
import time
from collections import Counter, defaultdict
from heapq import nlargest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import engine
from muse.recsys_v2 import PersonalizedPageRank, build_vibes

DB_PATH = ROOT / "data" / "wave.db"


def _weighted_v1(features: dict[str, float], weights: dict[str, float]) -> float:
    denom = sum(weights[k] for k in features)
    return sum(weights[k] * v for k, v in features.items()) / denom if denom else 0.5


def rank_v1_baseline(db, c, playable, excluded, tail, context, count, learned, now=None):
    """Exact reproduction of Muse RecSys v1 scoring for fair offline A/B comparison."""
    now = now or time.time()
    artist_rules = dict(db.execute("select artist,rule from artists"))
    lists = defaultdict(set)
    for pid, tid in db.execute("select pid,tid from items"):
        lists[tid].add(pid)
    tracks = {}
    known, rejected, cooling = set(), set(), set()
    recent, positive, negative, collection = [], [], [], []
    prefs = Counter()
    src, seed = c["source"], c["seed"]
    match_artist = engine.norm(seed)
    match_list = int(seed) if seed.isdecimal() else None
    seedset = set()
    for i, artist, title, liked, disliked, marked, fraction, last, skipped, plays, origin, album in db.execute(
        "select id,artist,title,liked,disliked,known,fraction,last,skipped,plays,origin,"
        "json_extract(meta,'$.album') from tracks"
    ):
        a = engine.norm(artist)
        key = engine.identity(artist, title, c["splitVersions"]) if c["dedup"] else i
        tracks[i] = a, key
        if (
            marked
            or liked
            or plays
            or (fraction > 0 and fraction >= c["familiar"])
            or (c["knownLists"] and i in lists)
        ):
            known.add(key)
        if disliked or i in excluded:
            rejected.add(key)
        cooling_down = bool(skipped and now - skipped < c["cooldown"] * 86400)
        if cooling_down:
            cooling.add(key)
        if artist_rules.get(a) == "block":
            continue
        prefs[a] += (
            c["likeBoost"] * liked
            + c["repeatBoost"] * math.log1p(plays)
            - c["dislikePenalty"] * disliked
            - c["skipPenalty"] * cooling_down
        )
        if disliked:
            negative.append((last, i))
            continue
        if liked:
            positive.append((last, i))
        if last and not skipped:
            recent.append((last, i))
        if (
            src == "all"
            and (liked or plays or i in lists or origin in ("file", "cloud", "import", "subsonic", "openverse"))
            or src == "liked"
            and liked
            or src == "track"
            and str(i) == seed
            or src == "list"
            and match_list in lists.get(i, ())
            or src == "artist"
            and a == match_artist
        ):
            collection.append((liked, last, i))
            seedset.add(i)

    recent_ids = [i for _, i in nlargest(10, recent)]
    anchor = recent_ids if src == "recent" else [i for _, _, i in nlargest(20, collection)]
    ref_lists = {p for i in seedset for p in lists.get(i, ())}
    artists = {tracks[i][0] for i in seedset}
    edges = defaultdict(list)
    for j, i, v in db.execute("select seed,candidate,strength from links"):
        if j in seedset:
            edges[i].append(v)
    ctx = [(i, v) for i, v in context if i in tracks][-10:]
    ctx.extend((i, c["recent"] * 0.82**j) for j, i in enumerate(recent_ids[:6]) if c["recent"])
    liked_ids = [i for _, i in nlargest(5, positive)]
    disliked_ids = [i for _, i in nlargest(5, negative)]
    needed = set(anchor + liked_ids + disliked_ids + [i for i, _ in ctx])
    refs = (
        {
            i: engine.prepare(raw)
            for i, raw in db.execute(
                "select id,meta from tracks where id in (" + ",".join("?" * len(needed)) + ")",
                tuple(needed),
            )
        }
        if needed
        else {}
    )
    weights = (learned if c["auto"] else c["weights"]).copy()
    weights["sound"] *= c["similarity"]
    weights["session"] *= c["sessionBoost"]
    pools = {True: [], False: []}
    unique = set()
    targets = [k for k in ("popularity", "energy", "valence") if c[k] is not None]
    query = "select id,liked,last,reported,meta from tracks"
    if playable:
        query += " where path!='' or stream!=''"
    for i, liked, last, reported, raw in db.execute(query):
        a, key = tracks[i]
        fresh = key not in known
        rule = artist_rules.get(a)
        if rule == "block" or key in rejected or key in cooling or (src == "track" and i in seedset):
            continue
        if c["novelty"] == 1 and not fresh or c["novelty"] == 0 and fresh:
            continue
        m = refs.get(i) or engine.prepare(raw)
        f = {}
        has_sound = any(k in m for k in ("genre", "energy", "valence", "vector"))
        distances = {j: engine.sound(m, other) for j, other in refs.items() if i != j} if has_sound else {}
        if seedset:
            taste = 0.32 + 0.22 * math.tanh(prefs[a]) + 0.26 * (a in artists) + 0.18 * (i in seedset)
            for neighbours, weight in ((liked_ids, c["likeBoost"]), (disliked_ids, -c["dislikePenalty"])):
                best = max((distances.get(j) or 0 for j in neighbours), default=0)
                taste += 0.25 * weight * max(0, (best - 0.6) / 0.4)
            f["taste"] = engine.clamp(taste)
            if ref_lists:
                assigned = lists.get(i, set())
                f["lists"] = len(ref_lists & assigned) / max(1, math.sqrt(len(assigned) * len(ref_lists)))
            rel = edges.get(i)
            if rel:
                f["related"] = engine.clamp(0.55 * max(rel) + 0.45 * (1 - 0.5 ** len(rel)))
            if has_sound:
                sim = engine.profile_match(distances.get(j) for j in anchor)
                if sim is not None:
                    f["sound"] = sim
        if ctx:
            delta = 0
            for j, v in ctx:
                sim = distances.get(j)
                delta += v * (1 if a == tracks[j][0] else (sim - 0.4 if sim is not None else 0))
            f["session"] = 0.5 + 0.5 * math.tanh(delta)
        opts = [1 - abs(c[k] - m[k]) if k in m else 0.35 for k in targets]
        if opts:
            f["mood"] = sum(opts) / len(opts)
        base = _weighted_v1(f, weights)
        pools[fresh].append((base, i, f, base))

    for pool in pools.values():
        pool.sort(reverse=True)
    result = []
    history = [tracks[i][0] for i in tail if i in tracks]
    for pos in range(count):
        prefer = round((pos + 1) * c["novelty"]) > sum(x["fresh"] for x in result)
        chosen = None
        blocked = set(history[-c["spacing"] :]) if c["spacing"] else set()
        for fresh in (prefer, not prefer):
            for idx, (_, i, _, _) in enumerate(pools[fresh]):
                if tracks[i][0] not in blocked and tracks[i][1] not in unique:
                    chosen = pools[fresh].pop(idx)
                    break
            if chosen:
                break
        if not chosen:
            break
        score, i, f, base = chosen
        history.append(tracks[i][0])
        unique.add(tracks[i][1])
        result.append(dict(id=i, fresh=fresh, score=round(score, 4), affinity=round(base, 4), features=f))
    return result, {}


def _ndcg_at_k(recs: list[int], hidden: set[int], k: int = 30) -> float:
    if not hidden:
        return 0.0
    dcg = 0.0
    for rank_idx, tid in enumerate(recs[:k], start=1):
        if tid in hidden:
            dcg += 1.0 / math.log2(rank_idx + 1)
    ideal_hits = min(k, len(hidden))
    idcg = sum(1.0 / math.log2(i + 1) for i in range(1, ideal_hits + 1))
    return dcg / idcg if idcg > 0 else 0.0


def run_benchmark(db_source: Path = DB_PATH) -> dict[str, dict[str, float]]:
    if not db_source.is_file():
        raise FileNotFoundError(f"Database not found: {db_source}")

    with tempfile.TemporaryDirectory(prefix="muse_eval_") as td:
        tmp_db = Path(td) / "wave_copy.db"
        shutil.copy2(db_source, tmp_db)
        db = sqlite3.connect(tmp_db)

        total_tracks = db.execute("select count(*) from tracks").fetchone()[0]
        playlists = db.execute(
            """select l.id, l.name, count(i.tid) as n
               from lists l join items i on l.id = i.pid
               group by l.id
               having n >= 5 and lower(l.name) != 'my favorites'
               order by n desc, l.id asc"""
        ).fetchall()

        # Quick timing check for PPR (read-only, no DB writes before holdout!)
        sample_seeds = {r[0] for r in db.execute("select tid from items limit 50")}
        t0 = time.perf_counter()
        ppr = PersonalizedPageRank(db)
        ppr_build_ms = (time.perf_counter() - t0) * 1000.0
        t0 = time.perf_counter()
        _ = ppr.score(sample_seeds)
        ppr_query_ms = (time.perf_counter() - t0) * 1000.0

        metrics = {
            "v1": {"recalls": [], "ndcgs": [], "hits": [], "seen": set(), "times_ms": []},
            "v2": {"recalls": [], "ndcgs": [], "hits": [], "seen": set(), "times_ms": []},
        }
        per_playlist = []

        for pid, name, size in playlists:
            tids = [r[0] for r in db.execute("select tid from items where pid=? order by tid", (pid,))]
            rng = random.Random(42 + pid)
            shuffled = list(tids)
            rng.shuffle(shuffled)
            n_hide = max(1, round(0.20 * len(shuffled)))
            hidden = set(shuffled[:n_hide])
            seeds = set(shuffled[n_hide:])

            cfg = engine.config(
                {
                    "source": "list",
                    "seed": str(pid),
                    "explore": 0,
                    "spacing": 3,
                    "novelty": 0.55,
                }
            )

            db.execute("savepoint eval_pl")
            try:
                db.executemany(
                    "delete from items where pid=? and tid=?", [(pid, tid) for tid in hidden]
                )

                t0 = time.perf_counter()
                rows_v1, _ = rank_v1_baseline(db, cfg, False, seeds, [], [], 30, engine.WEIGHTS)
                ms_v1 = (time.perf_counter() - t0) * 1000.0

                t0 = time.perf_counter()
                rows_v2, _ = engine.rank(db, cfg, False, seeds, [], [], 30, engine.WEIGHTS)
                ms_v2 = (time.perf_counter() - t0) * 1000.0
            finally:
                db.execute("rollback to eval_pl")
                db.execute("release eval_pl")

            ids_v1 = [r["id"] for r in rows_v1]
            ids_v2 = [r["id"] for r in rows_v2]

            r1 = len(set(ids_v1) & hidden) / len(hidden)
            r2 = len(set(ids_v2) & hidden) / len(hidden)
            n1 = _ndcg_at_k(ids_v1, hidden, 30)
            n2 = _ndcg_at_k(ids_v2, hidden, 30)

            metrics["v1"]["recalls"].append(r1)
            metrics["v1"]["ndcgs"].append(n1)
            metrics["v1"]["hits"].append(1.0 if r1 > 0 else 0.0)
            metrics["v1"]["seen"].update(ids_v1)
            metrics["v1"]["times_ms"].append(ms_v1)

            metrics["v2"]["recalls"].append(r2)
            metrics["v2"]["ndcgs"].append(n2)
            metrics["v2"]["hits"].append(1.0 if r2 > 0 else 0.0)
            metrics["v2"]["seen"].update(ids_v2)
            metrics["v2"]["times_ms"].append(ms_v2)

            per_playlist.append((name, size, len(hidden), r1, r2, n1, n2))

        # Run build_vibes AFTER holdout evaluation so embeddings/clusters never leak into holdout!
        t0 = time.perf_counter()
        vibes = build_vibes(db, force=True)
        vibes_ms = (time.perf_counter() - t0) * 1000.0

        db.close()

    def _agg(m):
        n = max(1, len(m["recalls"]))
        return {
            "recall30": sum(m["recalls"]) / n,
            "ndcg30": sum(m["ndcgs"]) / n,
            "hitrate30": sum(m["hits"]) / n,
            "coverage": len(m["seen"]) / max(1, total_tracks),
            "unique_recs": len(m["seen"]),
            "latency_ms": sum(m["times_ms"]) / n,
        }

    s1 = _agg(metrics["v1"])
    s2 = _agg(metrics["v2"])

    def _delta(a: float, b: float) -> str:
        if a <= 1e-9:
            return f"+{b:.4f}" if b > 0 else "0.0%"
        pct = (b - a) / a * 100.0
        return f"{pct:+.1f}%"

    print("=" * 74)
    print(f"Muse RecSys Offline Benchmark — Playlist Continuation Holdout (20% hidden)")
    print(f"Dataset: read-only copy of data/wave.db ({total_tracks} tracks, {len(playlists)} playlists >= 5)")
    print(f"Vibes: K={len(vibes)} clusters built in {vibes_ms:.1f}ms | PPR: build {ppr_build_ms:.1f}ms, query {ppr_query_ms:.2f}ms")
    print("=" * 74)
    print(f"{'Metric':<18} {'v1 Baseline':>14} {'v2 Engine':>14} {'Delta':>14}")
    print("-" * 74)
    print(f"{'Recall@30':<18} {s1['recall30']:>14.4f} {s2['recall30']:>14.4f} {_delta(s1['recall30'], s2['recall30']):>14}")
    print(f"{'NDCG@30':<18} {s1['ndcg30']:>14.4f} {s2['ndcg30']:>14.4f} {_delta(s1['ndcg30'], s2['ndcg30']):>14}")
    print(f"{'HitRate@30':<18} {s1['hitrate30']:>14.4f} {s2['hitrate30']:>14.4f} {_delta(s1['hitrate30'], s2['hitrate30']):>14}")
    print(f"{'Coverage':<18} {s1['coverage']:>13.2%} {s2['coverage']:>13.2%} {_delta(s1['coverage'], s2['coverage']):>14}")
    print(f"{'Unique Recs':<18} {s1['unique_recs']:>14d} {s2['unique_recs']:>14d} {_delta(s1['unique_recs'], s2['unique_recs']):>14}")
    print(f"{'Avg Latency (ms)':<18} {s1['latency_ms']:>14.1f} {s2['latency_ms']:>14.1f} {_delta(s1['latency_ms'], s2['latency_ms']):>14}")
    print("=" * 74)
    print("Top playlist deltas (Recall@30):")
    per_playlist.sort(key=lambda row: row[4] - row[3], reverse=True)
    for name, sz, nh, r1, r2, n1, n2 in per_playlist[:8]:
        print(f"  {name[:30]:<30} (n={sz:>3}, hide={nh:>2}): R@30 {r1:.3f} -> {r2:.3f} | NDCG {n1:.3f} -> {n2:.3f}")
    print("Discovered Vibes («Мои вайбы»):")
    for v in vibes:
        print(f"  [{v['id']:>2}] {v['name']:<36} ({v['count']:>4} tracks)")

    return {"v1": s1, "v2": s2}


if __name__ == "__main__":
    run_benchmark()
