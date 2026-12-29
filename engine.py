"""Bounded recommendation pipeline. Scores are affinities, not probabilities."""

import json
import math
import random
import re
import time
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime
from heapq import nlargest

YEAR = datetime.now().year
WEIGHTS = dict(sound=0.7, taste=0.8, lists=0.6, related=0.55, session=0.7, mood=0.55, social=0.5)
DEFAULT = dict(
    mode="mix",
    source="all",
    seed="",
    novelty=0.55,
    similarity=0.8,
    explore=0.18,
    popularity=None,
    energy=None,
    valence=None,
    start=1900,
    end=YEAR,
    spacing=6,
    recent=0.65,
    vocals="",
    languages="",
    genres="",
    noLanguages="",
    noGenres="",
    weights=WEIGHTS,
    auto=True,
    ai=0.75,
    familiar=0.5,
    knownLists=True,
    splitVersions=True,
    cooldown=3,
    forgotten=30,
    dedup=True,
    feedback=True,
    likeBoost=0.85,
    skipPenalty=0.35,
    dislikePenalty=0.85,
    repeatBoost=0.65,
    sessionBoost=0.9,
    strict=False,
)
MODES = {
    "mix": dict(novelty=0.55, explore=0.18),
    "new": dict(novelty=1, explore=0.3),
    "forgotten": dict(novelty=0, explore=0.1),
    "venture": dict(novelty=0.9, explore=0.85),
}


def clamp(n):
    return max(0.0, min(1.0, float(n)))


def config(raw):
    if not isinstance(raw, dict):
        raise ValueError("Нужны настройки")
    c = dict(DEFAULT)
    for k, default in DEFAULT.items():
        val = raw.get(k, default)
        if k == "weights":
            if not isinstance(val, dict):
                raise ValueError("Проверь веса")
            c[k] = {key: clamp(val.get(key, v)) for key, v in WEIGHTS.items()}
        elif isinstance(default, bool):
            c[k] = bool(val)
        elif isinstance(default, int):
            c[k] = max(0, min(9999, int(val)))
        elif isinstance(default, str):
            c[k] = str(val)[:500]
        elif val is not None or default is not None:
            c[k] = clamp(val)
    if c["source"] not in ("all", "liked", "recent", "artist", "album", "track", "list") or c["mode"] not in MODES:
        raise ValueError("Неизвестный источник или режим")
    if c["start"] > c["end"]:
        raise ValueError("Проверь диапазон лет")
    return c


def norm(t):
    return " ".join(unicodedata.normalize("NFKC", t).casefold().split())


def identity(artist, title, split=True):
    t = re.sub(
        r"\s*(?:[-–—(\[]\s*)?(?:\d{4}\s*)?re-?master(?:ed)?(?:\s+\d{4})?[])]?\s*$", "", norm(title)
    )
    if not split:
        t = re.sub(r"\s*[(\[\-–—][^()]*\b(?:remix|live|cover|version|acoustic|edit)\b.*$", "", t)
    return norm(artist) + " / " + t


def terms(text):
    return {norm(s) for s in re.split("[,;]", text or "") if s.strip()}


def prepare(raw):
    """Compute norms and genre tokens once per candidate, not per pair."""
    meta = json.loads(raw)
    for field in ("vector", "cf"):
        vector = meta.get(field)
        if vector:
            meta[field + "_norm"] = math.hypot(*vector)
    if meta.get("genre"):
        meta["genres"] = terms(meta["genre"])
    return meta


def affinity(a, b, field, model):
    x, y = a.get(field), b.get(field)
    if not x or not y or a.get(model) != b.get(model) or len(x) != len(y):
        return None
    denominator = a[field + "_norm"] * b[field + "_norm"]
    return clamp(math.sumprod(x, y) / denominator) if denominator else None


def sound(a, b):
    if a.get("model"):
        s = affinity(a, b, "vector", "model")
        if s is not None:
            return s
    parts = [1 - abs(a[k] - b[k]) for k in ("energy", "valence") if k in a and k in b]
    if a.get("genres") and b.get("genres"):
        parts.append(float(bool(a["genres"] & b["genres"])))
    return sum(parts) / len(parts) if parts else None


def profile_match(scores):
    # Consensus among independent neighbours should beat one accidental match.
    best = nlargest(3, (value for value in scores if value is not None))
    if not best:
        return None
    return 0.7 * best[0] + 0.3 * sum(best) / len(best)


def learn(weights, features, reward):
    # Online logistic regression, centered inputs and projected nonnegative weights.
    x = {k: v - 0.5 for k, v in features.items() if k in WEIGHTS}
    pred = 1 / (1 + math.exp(-sum(weights[k] * v for k, v in x.items())))
    return {k: round(clamp(w + 0.13 * (reward - pred) * x.get(k, 0)), 5) for k, w in weights.items()}


def weighted(features, weights):
    denom = sum(weights[k] for k in features)
    return sum(weights[k] * v for k, v in features.items()) / denom if denom else 0.5


def rank(db, c, playable, excluded, tail, context, count, learned, now=None):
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
    match_artist = norm(seed)
    if "\n" in seed:
        raw_album_artist, raw_album_name = seed.split("\n", 1)
        match_album_artist = norm(raw_album_artist)
        match_album_name = norm(raw_album_name)
    else:
        match_album_artist = ""
        match_album_name = norm(seed)
    match_list = int(seed) if seed.isdecimal() else None
    seedset = set()
    # Only ids, artists and deduplication keys stay resident for the entire catalogue.
    for i, artist, title, liked, disliked, marked, fraction, last, skipped, plays, origin, album in db.execute(
        "select id,artist,title,liked,disliked,known,fraction,last,skipped,plays,origin,json_extract(meta,'$.album') from tracks"
    ):
        a = norm(artist)
        alb = norm(album) if album else ""
        key = identity(artist, title, c["splitVersions"]) if c["dedup"] else i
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
            or src == "album"
            and match_album_name
            and alb == match_album_name
            and (not match_album_artist or a == match_album_artist)
        ):
            collection.append((liked, last, i))
            seedset.add(i)
    recent_ids = [i for _, i in nlargest(10, recent)]
    if src == "recent":
        seedset = set(recent_ids)
        anchor = recent_ids
    else:
        anchor = [i for _, _, i in nlargest(20, collection)]
    if src != "all" and not seedset:
        raise ValueError("Сначала выбери доступный источник волны")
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
    refs = {
        i: prepare(raw)
        for i, raw in db.execute(
            "select id,meta from tracks where id in (" + ",".join("?" * len(needed)) + ")", tuple(needed)
        )
    }
    filters = [
        (key, terms(c[inc]), terms(c[exc]))
        for key, inc, exc in (("genre", "genres", "noGenres"), ("language", "languages", "noLanguages"))
    ]
    weights = (learned if c["auto"] else c["weights"]).copy()
    weights["sound"] *= c["similarity"]
    weights["session"] *= c["sessionBoost"]
    pools = {True: [], False: []}
    stats = Counter()
    unique = set()
    targets = [k for k in ("popularity", "energy", "valence") if c[k] is not None]
    query = "select id,liked,last,reported,meta from tracks"
    if playable:
        query += " where path!='' or stream!=''"
        stats["missing"] = db.execute(
            "select count(*) from tracks where path='' and stream=''"
        ).fetchone()[0]
    for i, liked, last, reported, raw in db.execute(query):
        a, key = tracks[i]
        fresh = key not in known
        rule = artist_rules.get(a)
        if rule == "block" or key in rejected or key in cooling or (src == "track" and i in seedset):
            stats["hidden"] += 1
            continue
        if c["mode"] == "forgotten" and (not liked or now - last < c["forgotten"] * 86400):
            continue
        if c["novelty"] == 1 and not fresh or c["novelty"] == 0 and fresh:
            stats["familiar"] += 1
            continue
        # No estimate for tracks without evidence. Never confuse missing data with 0.
        m = refs.get(i) or prepare(raw)
        risk = 1.0 if reported else m.get("ai")
        if rule != "allow" and risk is not None and risk >= c["ai"]:
            stats["ai"] += 1
            continue
        if (
            m.get("year")
            and not c["start"] <= m["year"] <= c["end"]
            or not m.get("year")
            and (c["start"] > 1900 or c["end"] < YEAR)
            or c["vocals"]
            and m.get("vocals") != c["vocals"]
            or any(
                (inc and not inc & terms(m.get(k))) or exc & terms(m.get(k)) for k, inc, exc in filters
            )
        ):
            stats["filter"] += 1
            continue
        if c["strict"] and any(k not in m for k in targets):
            continue
        f = {}
        has_sound = any(k in m for k in ("genre", "energy", "valence", "vector"))
        distances = {}
        if has_sound:
            distances = {j: sound(m, other) for j, other in refs.items() if i != j}
        if seedset:
            taste = 0.32 + 0.22 * math.tanh(prefs[a]) + 0.26 * (a in artists) + 0.18 * (i in seedset)
            for neighbours, weight in (
                (liked_ids, c["likeBoost"]),
                (disliked_ids, -c["dislikePenalty"]),
            ):
                best = max((distances.get(j) or 0 for j in neighbours), default=0)
                taste += 0.25 * weight * max(0, (best - 0.6) / 0.4)
            f["taste"] = clamp(taste)
            if ref_lists:
                assigned = lists.get(i, set())
                f["lists"] = len(ref_lists & assigned) / max(
                    1, math.sqrt(len(assigned) * len(ref_lists))
                )
            rel = edges.get(i)
            if rel:
                f["related"] = clamp(0.55 * max(rel) + 0.45 * (1 - 0.5 ** len(rel)))
            if has_sound:
                sim = profile_match(distances.get(j) for j in anchor)
                if sim is not None:
                    f["sound"] = sim
            if m.get("cf"):
                social = profile_match(affinity(m, refs[j], "cf", "cohort") for j in anchor if j != i)
                if social is not None:
                    f["social"] = social
        if ctx:
            delta = 0
            for j, v in ctx:
                sim = distances.get(j)
                delta += v * (1 if a == tracks[j][0] else (sim - 0.4 if sim is not None else 0))
            f["session"] = 0.5 + 0.5 * math.tanh(delta)
        opts = [1 - abs(c[k] - m[k]) if k in m else 0.35 for k in targets]
        if opts:
            f["mood"] = sum(opts) / len(opts)
        base = weighted(f, weights)
        score = (1 - c["explore"]) * base + c["explore"] * (
            0.65 * random.random() + 0.35 * (a not in artists)
        )
        pools[fresh].append((score, i, f, base))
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
        result.append(
            dict(
                id=i,
                fresh=fresh,
                score=round(score, 4),
                affinity=round(base, 4),
                features={k: round(v, 4) for k, v in f.items()},
                weights=weights,
            )
        )
    if len(result) < count and any(pools.values()):
        stats["spacing"] = sum(len(p) for p in pools.values())
    return result, stats
