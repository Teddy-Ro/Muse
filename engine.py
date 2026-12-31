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

from muse.neural_seq import score_neural_sequence
from muse.recsys_v2 import (
    MOOD_AXES,
    ContextualBandit,
    PersonalizedPageRank,
    _base_model,
    _playlist_weight,
    build_multi_interest,
    build_session_steering,
    get_clap_presets,
    get_vibes,
    has_column,
    ingest_feature_record,
    load_embeddings_map,
    load_tags_map,
    mmr_select,
    score_preset_match,
    table_exists,
    update_bandit,
)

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
    rebalanceOffset=0,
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
        elif k == "rebalanceOffset":
            c[k] = max(0, min(10, int(val)))
        elif isinstance(default, bool):
            c[k] = bool(val)
        elif isinstance(default, int):
            c[k] = max(0, min(9999, int(val)))
        elif isinstance(default, str):
            c[k] = str(val)[:500]
        elif val is not None or default is not None:
            c[k] = clamp(val)
    if (
        c["source"] not in ("all", "liked", "recent", "artist", "album", "track", "list", "vibe", "preset")
        or c["mode"] not in MODES
    ):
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
    # Neutral 0.5 centering for missing signals removes denominator bias
    # where tracks with sparse metadata got artificially boosted or penalized.
    total = sum(weights.values())
    if not total:
        return 0.5
    return sum(w * features.get(k, 0.5) for k, w in weights.items()) / total


def rank(db, c, playable, excluded, tail, context, count, learned, now=None, preset_vector=None):
    now = now or time.time()
    if preset_vector is None and isinstance(c.get("presetVector"), list):
        preset_vector = c["presetVector"]
    artist_rules = dict(db.execute("select artist,rule from artists"))
    pl_names = dict(db.execute("select id,name from lists"))
    lists = defaultdict(set)
    pl_sizes = Counter()
    for pid, tid in db.execute("select pid,tid from items"):
        lists[tid].add(pid)
        pl_sizes[pid] += 1
    tracks = {}
    tracks_artist = {}
    tracks_album = {}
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
    match_vibe = int(seed) if src == "vibe" and seed.isdecimal() else None
    vibe_tids = set()
    if src == "vibe" and match_vibe is not None:
        if table_exists(db, "embeddings"):
            vibe_tids = {
                r[0]
                for r in db.execute("select tid from embeddings where cluster_id=?", (match_vibe,))
            }
        if not vibe_tids:
            for v in get_vibes(db):
                if v["id"] == match_vibe:
                    vibe_tids = set(v["tracks"])
                    break

    has_cand = has_column(db, "tracks", "candidate")
    cand_col = "coalesce(candidate,0)" if has_cand else "0"
    seedset = set()
    # Only ids, artists and deduplication keys stay resident for the entire catalogue.
    for (
        i,
        artist,
        title,
        liked,
        disliked,
        marked,
        fraction,
        last,
        skipped,
        plays,
        origin,
        album,
        is_cand,
    ) in db.execute(
        f"select id,artist,title,liked,disliked,known,fraction,last,skipped,plays,origin,"
        f"json_extract(meta,'$.album'),{cand_col} from tracks"
    ):
        a = norm(artist)
        alb = norm(album) if album else ""
        key = identity(artist, title, c["splitVersions"]) if c["dedup"] else i
        tracks[i] = a, key
        tracks_artist[i] = a
        if alb:
            tracks_album[i] = alb
        if (
            marked
            or liked
            or plays
            or (fraction > 0 and fraction >= c["familiar"])
            or (c["knownLists"] and i in lists)
            or (c["mode"] == "new" and (last > 0 or skipped > 0 or fraction > 0.02))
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
            and not is_cand
            and (liked or plays or i in lists or origin in ("file", "cloud", "import", "subsonic", "openverse"))
            or src == "liked"
            and liked
            or src == "track"
            and str(i) == seed
            or src == "list"
            and match_list in lists.get(i, ())
            or src == "vibe"
            and i in vibe_tids
            or src == "artist"
            and a == match_artist
            or src == "album"
            and match_album_name
            and alb == match_album_name
            and (not match_album_artist or a == match_album_artist)
        ):
            collection.append((liked, last, i))
            seedset.add(i)

    total_tracks = len(tracks)
    recent_ids = [i for _, i in nlargest(10, recent)]
    if src == "recent":
        seedset = set(recent_ids)

    # Optional enrichment tables (gracefully empty on legacy DBs)
    tags_map = load_tags_map(db)
    emb_map = load_embeddings_map(db)

    # CLAP vibe presets (`source="preset"` or explicit `preset_vector`)
    preset_scores = {}
    preset_active = src == "preset" or bool(preset_vector)
    if preset_active:
        if preset_vector:
            preset_target = preset_vector
        else:
            known_presets = {p["id"] for p in get_clap_presets(db)}
            if seed not in known_presets:
                raise ValueError("Сначала выбери доступный источник волны")
            preset_target = seed
        preset_scores = score_preset_match(
            db,
            preset_target,
            track_embeddings=emb_map,
            track_tags=tags_map,
        )
        if src == "preset" and preset_scores:
            top_preset = nlargest(
                12,
                (
                    (sc, tid)
                    for tid, sc in preset_scores.items()
                    if tid in tracks and tracks[tid][1] not in rejected and artist_rules.get(tracks[tid][0]) != "block"
                ),
            )
            for sc, tid in top_preset:
                if sc >= 0.55 or len(seedset) < 5:
                    seedset.add(tid)
                    collection.append((sc, 0.0, tid))

    if src not in ("all", "preset") and not seedset:
        raise ValueError("Сначала выбери доступный источник волны")

    # Multi-Interest profile (avoids truncating large libraries / playlists to 20 anchors)
    collection_sorted = sorted(collection, reverse=True)
    multi_interest = (
        build_multi_interest(
            db,
            seedset,
            tracks_artist,
            lists,
            pl_names,
            pl_sizes,
            tags_map,
            emb_map,
            total_tracks,
            collection_sorted,
            use_saved_clusters=(src in ("all", "liked", "recent")),
        )
        if len(seedset) >= 2
        else None
    )
    if src == "recent":
        anchor = recent_ids
    elif len(seedset) > 20 and multi_interest and multi_interest.anchor_ids:
        anchor = multi_interest.anchor_ids
    else:
        anchor = [i for _, _, i in nlargest(20, collection)]

    # Playlist IDF weights (giant playlists like My Favorites downweighted)
    pl_w = {
        pid: _playlist_weight(pl_names.get(pid, ""), sz, total_tracks)
        for pid, sz in pl_sizes.items()
    }
    seed_pl_hits = Counter(p for i in seedset for p in lists.get(i, ()))
    ref_pl_w = {
        p: pl_w[p] * (0.4 + 0.6 * min(1.0, hits / max(1, min(len(seedset), pl_sizes[p]))))
        for p, hits in seed_pl_hits.items()
    }
    ref_pl_norm = math.sqrt(sum(v * v for v in ref_pl_w.values())) if ref_pl_w else 0.0

    artists = {tracks[i][0] for i in seedset}
    edges = defaultdict(list)
    link_count = 0
    for j, i, v in db.execute("select seed,candidate,strength from links"):
        link_count += 1
        if j in seedset:
            edges[i].append(v)
        if i in seedset:
            edges[j].append(v * 0.85)

    # Personalized PageRank across playlists, artists, artist_links, bidirectional links, tags, albums
    ppr_scores = {}
    if seedset and (pl_sizes or link_count or tags_map or table_exists(db, "artist_links") or len(tracks_album) >= 2):
        ppr_scores = PersonalizedPageRank(db).score(seedset)

    # Live Rocchio contrastive session steering + passive recent context
    ctx_explicit = [(i, v) for i, v in context if i in tracks][-10:]
    recent_ctx = [(i, c["recent"] * 0.82**j) for j, i in enumerate(recent_ids[:6]) if c["recent"]]
    steering = build_session_steering(db, ctx_explicit)

    liked_ids = [i for _, i in nlargest(5, positive)]
    disliked_ids = [i for _, i in nlargest(5, negative)]
    needed = set(
        anchor
        + liked_ids
        + disliked_ids
        + [i for i, _ in ctx_explicit]
        + [i for i, _ in recent_ctx]
        + [i for i in tail[-4:] if i in tracks]
    )
    refs = {}
    if needed:
        refs = {
            i: prepare(raw)
            for i, raw in db.execute(
                "select id,meta from tracks where id in (" + ",".join("?" * len(needed)) + ")",
                tuple(needed),
            )
        }
        for i, m in refs.items():
            if not m.get("vector"):
                e_info = emb_map.get(i)
                if e_info and e_info["vec"]:
                    m["vector"] = e_info["vec"]
                    m["model"] = _base_model(e_info["model"]) or "emb"
                    m["vector_norm"] = math.hypot(*e_info["vec"])

    filters = [
        (key, terms(c[inc]), terms(c[exc]))
        for key, inc, exc in (("genre", "genres", "noGenres"), ("language", "languages", "noLanguages"))
    ]
    weights = (learned if c["auto"] else c["weights"]).copy()
    weights["sound"] *= c["similarity"]
    weights["session"] *= c["sessionBoost"]

    score_weights = dict(weights)
    if c["auto"]:
        score_weights["graph"] = 0.72
        score_weights["cluster"] = 0.58
        score_weights["neural"] = 0.66
        if steering.active:
            score_weights["session"] = round(score_weights["session"] * (1.0 + 1.8 * steering.strength), 5)
    else:
        score_weights["graph"] = round(0.5 * (weights["related"] + weights["lists"]), 5)
        score_weights["cluster"] = round(0.5 * (weights["sound"] + weights["lists"]), 5)
        score_weights["neural"] = round(0.85 * weights["session"], 5)
        if steering.active:
            score_weights["session"] = round(score_weights["session"] * (1.0 + 1.5 * steering.strength), 5)
    if preset_active:
        score_weights["mood"] = round(max(1.85, score_weights.get("mood", 0.55) * 2.6), 5)
        if preset_vector:
            score_weights["sound"] = round(max(1.6, score_weights.get("sound", 0.7) * 2.0), 5)

    neural_scores = (
        score_neural_sequence(db, tail, ctx_explicit, now=now)
        if score_weights.get("neural", 0.0) > 0.0
        else {}
    )

    # Contextual Bandit (Thompson Sampling) when exploring in auto mode
    bandit = None
    bandit_theta = None
    if c["explore"] > 0 and c["auto"]:
        bandit = ContextualBandit.load(db)
        bandit_theta = bandit.sample_theta(beta=c["explore"])

    pools = {True: [], False: []}
    stats = Counter()
    tail_set = {int(t) for t in (tail or ())}
    track_attrs = {}
    for tid in tail[-4:]:
        if tid in tracks and tid in refs:
            rm = refs[tid]
            e_info = emb_map.get(tid)
            track_attrs[tid] = {
                "artist": tracks[tid][0],
                "album": tracks_album.get(tid, ""),
                "cluster_id": e_info["cluster_id"] if e_info else None,
                "tags": set(tags_map.get(tid, ())) | rm.get("genres", set()),
                "energy": rm.get("energy"),
                "valence": rm.get("valence"),
                "bpm": rm.get("bpm"),
            }

    targets = [k for k in ("popularity", "energy", "valence") if c[k] is not None]
    query = "select id,liked,last,reported,meta from tracks"
    if playable:
        query += " where path!='' or stream!=''"
        stats["missing"] = db.execute(
            "select count(*) from tracks where path='' and stream=''"
        ).fetchone()[0]

    use_cluster = bool(
        multi_interest and (len(multi_interest.clusters) >= 2 or src in ("all", "liked", "list", "vibe"))
    )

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
        e_info = emb_map.get(i)
        if not m.get("vector") and e_info and e_info["vec"]:
            m["vector"] = e_info["vec"]
            m["model"] = _base_model(e_info["model"]) or "emb"
            m["vector_norm"] = math.hypot(*e_info["vec"])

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
        t_tags = tags_map.get(i)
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
            if ref_pl_w:
                assigned = lists.get(i, set())
                common = assigned & ref_pl_w.keys()
                if common:
                    cand_pl_norm = math.sqrt(sum(pl_w[p] * pl_w[p] for p in assigned))
                    raw_lists = sum(pl_w[p] * ref_pl_w[p] for p in common) / max(
                        1e-6, cand_pl_norm * ref_pl_norm
                    )
                    f["lists"] = clamp(0.5 + 0.5 * clamp(raw_lists))
            rel = edges.get(i)
            if rel:
                raw_rel = clamp(0.55 * max(rel) + 0.45 * (1 - 0.5 ** len(rel)))
                f["related"] = clamp(0.5 + 0.5 * raw_rel)
            ppr_val = ppr_scores.get(i, 0.0)
            if ppr_val > 0.0 and score_weights.get("graph", 0.0) > 0.0:
                f["graph"] = clamp(0.5 + 0.5 * ppr_val)
            if use_cluster and score_weights.get("cluster", 0.0) > 0.0:
                c_sim = multi_interest.score(
                    a,
                    m,
                    t_tags,
                    lists.get(i, set()),
                    e_info["vec"] if e_info else None,
                    e_info["model"] if e_info else "",
                )
                if c_sim > 0.0:
                    f["cluster"] = clamp(0.5 + 0.5 * c_sim)
            if has_sound:
                sim = profile_match(distances.get(j) for j in anchor)
                if sim is not None:
                    f["sound"] = sim
            if m.get("cf"):
                social = profile_match(affinity(m, refs[j], "cf", "cohort") for j in anchor if j != i)
                if social is not None:
                    f["social"] = social

        if steering.active or recent_ctx:
            delta = 0.0
            if steering.active:
                delta += steering.score_delta(
                    i,
                    a,
                    m,
                    t_tags,
                    e_info["vec"] if e_info else None,
                    e_info["model"] if e_info else "",
                    distances,
                    mood_vec=e_info["mood_vec"] if e_info else None,
                )
            for j, v in recent_ctx:
                sim = distances.get(j)
                delta += 0.45 * v * (1 if a == tracks[j][0] else (sim - 0.4 if sim is not None else 0))
            f["session"] = 0.5 + 0.5 * math.tanh(delta)

        n_score = neural_scores.get(i)
        if n_score is not None:
            f["neural"] = n_score

        # Fix mood=0.35 bug: only include mood when at least one target attribute exists on track.
        opts = [1 - abs(c[k] - m[k]) for k in targets if k in m]
        if opts:
            f["mood"] = sum(opts) / len(opts)
        if preset_active and i in preset_scores:
            ps = preset_scores[i]
            f["mood"] = clamp(0.70 * ps + 0.30 * f["mood"]) if "mood" in f else ps
            if preset_vector or (e_info and e_info["vec"]):
                f["sound"] = max(f.get("sound", 0.0), ps)

        base = weighted(f, score_weights)
        if c["explore"] > 0 and bandit is not None and bandit_theta is not None:
            b_score = bandit.score_with_theta(bandit_theta, f, now=now)
            score = (1 - c["explore"]) * base + c["explore"] * (
                0.60 * b_score + 0.22 * random.random() + 0.18 * (a not in artists)
            )
        elif c["explore"] > 0:
            score = (1 - c["explore"]) * base + c["explore"] * (
                0.65 * random.random() + 0.35 * (a not in artists)
            )
        else:
            score = base

        # Prevent recently played / tail tracks from popping back to the top when switching modes
        if i in tail_set:
            score = max(0.0, score - 0.30)
        elif last and 0 <= now - last < 21600 and c["mode"] in ("mix", "venture") and src != "recent":
            recency_decay = 1.0 - (now - last) / 21600.0
            score = max(0.0, score - 0.18 * recency_decay)

        pools[fresh].append((score, i, f, base))
        mv = e_info["mood_vec"] if e_info else None
        mv_energy = mv[4] if mv and len(mv) >= 7 else None
        mv_valence = mv[5] if mv and len(mv) >= 7 else None
        mv_bpm = (60.0 + 140.0 * mv[6]) if mv and len(mv) >= 7 else None
        track_attrs[i] = {
            "artist": a,
            "album": tracks_album.get(i, ""),
            "cluster_id": e_info["cluster_id"] if e_info else None,
            "tags": (set(t_tags) if t_tags else set()) | m.get("genres", set()),
            "energy": m.get("energy") if m.get("energy") is not None else mv_energy,
            "valence": m.get("valence") if m.get("valence") is not None else mv_valence,
            "bpm": m.get("bpm") if m.get("bpm") is not None else mv_bpm,
        }

    for pool in pools.values():
        pool.sort(reverse=True)

    result, remaining = mmr_select(
        pools,
        tracks,
        track_attrs,
        tail,
        count,
        c["novelty"],
        c["spacing"],
        c["explore"],
        score_weights,
    )
    if remaining:
        stats["spacing"] = remaining
    return result, stats
