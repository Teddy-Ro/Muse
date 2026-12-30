"""Muse RecSys v2: taste clustering ("Мои вайбы"), 2D song map, Personalized PageRank,
Rocchio contrastive session steering, Bayesian Thompson-Sampling contextual bandit,
multi-interest matching, MMR diversification, and live queue rebalancing.

Pure Python stdlib only (no numpy/scipy/sklearn) to keep memory footprint minimal.
Gracefully degrades when enrichment tables (`track_tags`, `artist_links`, `embeddings`,
`clusters`, `bandit_state`, `tracks.candidate`) are absent.
"""

from __future__ import annotations

import json
import math
import random
import re
import sqlite3
import struct
import time
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime
from heapq import nlargest
from typing import Any

# ---------------------------------------------------------------------------
# Basic pure-Python utilities (kept local to avoid circular import with engine)
# ---------------------------------------------------------------------------

MOOD_AXES = ("aggressive", "sad", "happy", "relaxed", "energy", "valence", "bpm_norm")

DEFAULT_CLAP_PRESETS: list[dict[str, Any]] = [
    {
        "id": "aggressive_metal",
        "name": "Агрессивный метал",
        "prompt": "aggressive heavy metal distorted guitars intense drums shouting",
        "mood_target": {"aggressive": 0.9, "energy": 0.9, "sad": 0.1, "relaxed": 0.05},
        "tags": {
            "metal",
            "heavy metal",
            "power metal",
            "death metal",
            "black metal",
            "thrash",
            "metalcore",
            "industrial",
            "hardcore",
            "nu metal",
            "метал",
        },
    },
    {
        "id": "epic_orchestral",
        "name": "Эпичный оркестр",
        "prompt": "epic cinematic orchestral soundtrack choir dramatic brass",
        "mood_target": {"energy": 0.8, "aggressive": 0.45, "relaxed": 0.2},
        "tags": {
            "orchestral",
            "epic",
            "soundtrack",
            "symphonic",
            "symphonic metal",
            "cinematic",
            "score",
            "classical",
            "choir",
            "классика",
        },
    },
    {
        "id": "dark_rock",
        "name": "Мрачный рок",
        "prompt": "dark alternative rock moody brooding guitars intense",
        "mood_target": {"aggressive": 0.65, "valence": 0.25, "energy": 0.75},
        "tags": {
            "rock",
            "alternative rock",
            "gothic",
            "gothic rock",
            "darkwave",
            "post-punk",
            "hard rock",
            "grunge",
            "dark",
        },
    },
    {
        "id": "sad_ballad",
        "name": "Грустная баллада",
        "prompt": "sad melancholic emotional slow piano ballad",
        "mood_target": {"sad": 0.9, "energy": 0.25, "valence": 0.2, "aggressive": 0.05},
        "tags": {
            "sad",
            "ballad",
            "melancholic",
            "melancholy",
            "emo",
            "slowcore",
            "piano",
            "post-punk",
            "doom",
            "грусть",
        },
    },
    {
        "id": "night_chill",
        "name": "Ночной чилл",
        "prompt": "calm atmospheric night chill ambient relaxing lo-fi",
        "mood_target": {"relaxed": 0.9, "energy": 0.2, "aggressive": 0.05},
        "tags": {
            "ambient",
            "chill",
            "chillout",
            "lo-fi",
            "lofi",
            "downtempo",
            "atmospheric",
            "sleep",
            "calm",
            "эмбиент",
        },
    },
    {
        "id": "workout_drive",
        "name": "Драйв и спорт",
        "prompt": "high energy fast workout pump up hip hop rock",
        "mood_target": {"energy": 0.95, "bpm_norm": 0.85, "aggressive": 0.6, "relaxed": 0.05},
        "tags": {
            "workout",
            "phonk",
            "drum and bass",
            "dnb",
            "hip-hop",
            "rap",
            "electronic",
            "punk",
            "hard rock",
            "dance",
        },
    },
    {
        "id": "happy_upbeat",
        "name": "Бодрый позитив",
        "prompt": "happy upbeat cheerful energetic pop rock",
        "mood_target": {"happy": 0.9, "valence": 0.85, "energy": 0.75, "sad": 0.05},
        "tags": {
            "pop",
            "indie pop",
            "dance",
            "disco",
            "funk",
            "upbeat",
            "happy",
            "synthpop",
            "pop rock",
            "party",
            "поп",
        },
    },
    {
        "id": "acoustic_warm",
        "name": "Акустика и тепло",
        "prompt": "warm acoustic guitar unplugged folk intimate vocals",
        "mood_target": {"relaxed": 0.75, "energy": 0.35, "aggressive": 0.05},
        "tags": {
            "acoustic",
            "folk",
            "indie folk",
            "unplugged",
            "singer-songwriter",
            "guitar",
            "jazz",
            "акустика",
        },
    },
]
BANDIT_SIGNALS = (
    "sound",
    "taste",
    "lists",
    "related",
    "session",
    "mood",
    "social",
    "graph",
    "cluster",
)
BANDIT_DIM = len(BANDIT_SIGNALS) + 4  # 9 signals + intercept + sin(h) + cos(h) + weekend

GENERIC_PLAYLIST_NAMES = {
    "my favorites",
    "favorites",
    "favourites",
    "liked",
    "liked songs",
    "избранное",
    "мне нравится",
    "любимое",
    "любимые треки",
}

_MOOD_TAG_LEXICON: dict[str, set[str]] = {
    "aggressive": {
        "metal",
        "heavy metal",
        "power metal",
        "death metal",
        "black metal",
        "thrash",
        "metalcore",
        "hardcore",
        "punk",
        "industrial",
        "phonk",
        "aggressive",
        "hard rock",
        "nu metal",
        "dubstep",
        "drum and bass",
        "dnb",
        "rage",
        "тяжёлый рок",
        "метал",
    },
    "sad": {
        "sad",
        "melancholic",
        "melancholy",
        "depressive",
        "emo",
        "doom",
        "darkwave",
        "post-punk",
        "post punk",
        "shoegaze",
        "slowcore",
        "ballad",
        "blues",
        "грусть",
        "меланхолия",
        "пост-панк",
    },
    "happy": {
        "happy",
        "upbeat",
        "pop",
        "dance",
        "disco",
        "funk",
        "party",
        "cheerful",
        "synthpop",
        "electropop",
        "eurodance",
        "indie pop",
        "ska",
        "reggae",
        "поп",
        "танцевальная",
    },
    "relaxed": {
        "relaxed",
        "chill",
        "chillout",
        "ambient",
        "lo-fi",
        "lofi",
        "acoustic",
        "piano",
        "classical",
        "jazz",
        "downtempo",
        "sleep",
        "calm",
        "meditation",
        "folk",
        "instrumental",
        "эмбиент",
        "классика",
        "акустика",
    },
}

_MOOD_RU_BOOST = {
    "aggressive": "Агрессивнее",
    "sad": "Меланхоличнее",
    "happy": "Позитивнее",
    "relaxed": "Спокойнее",
    "energy": "Энергичнее",
    "valence": "Светлее",
    "bpm_norm": "Быстрее",
    "bpm": "Быстрее",
}

_MOOD_RU_AVOID = {
    "aggressive": "Агрессивное",
    "sad": "Грустное",
    "happy": "Весёлое",
    "relaxed": "Спокойное",
    "energy": "Тяжёлое",
    "valence": "Мрачное",
    "bpm_norm": "Медленнее",
    "bpm": "Медленнее",
}

_LOCAL_DDL = {
    "clusters": """
        create table if not exists clusters(
            id integer primary key,
            name text not null,
            user_named integer default 0,
            tags text default '[]',
            mood text default '{}',
            centroid blob,
            updated real not null
        )
    """,
    "embeddings": """
        create table if not exists embeddings(
            tid integer primary key references tracks(id) on delete cascade,
            model text not null,
            dim integer not null,
            vec blob,
            mood_vec blob,
            map_x real,
            map_y real,
            cluster_id integer,
            updated real not null
        )
    """,
    "bandit_state": """
        create table if not exists bandit_state(
            k text primary key,
            value text not null,
            updated real not null
        )
    """,
    "track_tags": """
        create table if not exists track_tags(
            tid integer references tracks(id) on delete cascade,
            tag text not null,
            weight real not null,
            source text not null,
            primary key(tid, tag, source)
        )
    """,
    "enrich_state": """
        create table if not exists enrich_state(
            tid integer primary key references tracks(id) on delete cascade,
            mbid_at real default 0,
            meta_at real default 0,
            links_at real default 0,
            audio_at real default 0
        )
    """,
}


def _clamp(n: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, float(n)))


def _norm(t: str | None) -> str:
    return " ".join(unicodedata.normalize("NFKC", t or "").casefold().split())


def _terms(text: str | None) -> set[str]:
    return {_norm(s) for s in re.split("[,;]", text or "") if s.strip()}


def table_exists(db: sqlite3.Connection, name: str) -> bool:
    row = db.execute(
        "select 1 from sqlite_master where type='table' and name=?", (name,)
    ).fetchone()
    return row is not None


def has_column(db: sqlite3.Connection, table: str, col: str) -> bool:
    try:
        rows = db.execute(f"pragma table_info({table})").fetchall()
    except sqlite3.Error:
        return False
    return any(r[1] == col for r in rows)


def _ensure_local_table(db: sqlite3.Connection, name: str) -> bool:
    if table_exists(db, name):
        return True
    ddl = _LOCAL_DDL.get(name)
    if not ddl:
        return False
    try:
        db.execute(ddl)
        return True
    except sqlite3.Error:
        return False


def pack_f16(vec: list[float]) -> bytes:
    if not vec:
        return b""
    clamped = [max(-65000.0, min(65000.0, float(x))) for x in vec]
    return struct.pack(f"<{len(clamped)}e", *clamped)


def unpack_f16(blob: bytes | None, dim: int | None = None) -> list[float]:
    if not blob:
        return []
    if isinstance(blob, str):
        try:
            parsed = json.loads(blob)
            if isinstance(parsed, list):
                return [float(x) for x in parsed]
        except (ValueError, TypeError):
            return []
    if not isinstance(blob, (bytes, bytearray, memoryview)):
        return []
    n_bytes = len(blob)
    if dim and dim > 0:
        if n_bytes == dim * 2:
            return list(struct.unpack(f"<{dim}e", blob))
        if n_bytes == dim * 4:
            return list(struct.unpack(f"<{dim}f", blob))
    if n_bytes % 2 == 0 and n_bytes > 0:
        return list(struct.unpack(f"<{n_bytes // 2}e", blob))
    return []


def _l2_normalize_sparse(vec: dict[str, float]) -> dict[str, float]:
    norm_sq = sum(v * v for v in vec.values())
    if norm_sq <= 1e-12:
        return {}
    inv = 1.0 / math.sqrt(norm_sq)
    return {k: v * inv for k, v in vec.items()}


def _sparse_dot(a: dict[str, float], b: dict[str, float]) -> float:
    if not a or not b:
        return 0.0
    if len(a) > len(b):
        a, b = b, a
    total = 0.0
    for k, v in a.items():
        bv = b.get(k)
        if bv is not None:
            total += v * bv
    return total


def _dense_cosine(a: list[float], b: list[float]) -> float | None:
    if not a or not b or len(a) != len(b):
        return None
    na = math.hypot(*a)
    nb = math.hypot(*b)
    if na <= 1e-12 or nb <= 1e-12:
        return None
    return max(-1.0, min(1.0, math.sumprod(a, b) / (na * nb)))


def _is_generic_playlist(name: str, size: int, total_tracks: int) -> bool:
    n = _norm(name)
    if n in GENERIC_PLAYLIST_NAMES:
        return True
    if total_tracks >= 60 and size >= 100 and size > 0.30 * total_tracks:
        return True
    return False


def _playlist_weight(name: str, size: int, total_tracks: int) -> float:
    base = 1.0 / math.sqrt(max(1, size))
    if _is_generic_playlist(name, size, total_tracks):
        return base * 0.15
    return base


def load_tags_map(db: sqlite3.Connection) -> dict[int, dict[str, float]]:
    """Load weighted tags per track from `track_tags` (empty dict if table absent)."""
    out: dict[int, dict[str, float]] = defaultdict(dict)
    if not table_exists(db, "track_tags"):
        return out
    try:
        for tid, tag, weight in db.execute("select tid, tag, weight from track_tags"):
            t = _norm(tag)
            if not t:
                continue
            w = float(weight or 0.0)
            if w > out[tid].get(t, 0.0):
                out[tid][t] = w
    except sqlite3.Error:
        pass
    return out


def load_embeddings_map(db: sqlite3.Connection) -> dict[int, dict[str, Any]]:
    """Load `embeddings` rows keyed by track id (empty dict if table absent)."""
    out: dict[int, dict[str, Any]] = {}
    if not table_exists(db, "embeddings"):
        return out
    try:
        for tid, model, dim, vec, mood_vec, mx, my, cid in db.execute(
            "select tid, model, dim, vec, mood_vec, map_x, map_y, cluster_id from embeddings"
        ):
            out[tid] = {
                "model": model or "",
                "dim": int(dim or 0),
                "vec": unpack_f16(vec, dim),
                "mood_vec": unpack_f16(mood_vec),
                "map_x": mx,
                "map_y": my,
                "cluster_id": cid,
            }
    except sqlite3.Error:
        pass
    return out


def _base_model(model: str | None) -> str:
    s = (model or "").strip().lower()
    if s.startswith("umap:"):
        s = s[5:].strip()
    return s


def _compatible_emb_model(a: str | None, b: str | None) -> bool:
    ba, bb = _base_model(a), _base_model(b)
    if not ba or not bb:
        return True
    if ba == bb:
        return True
    if "clap" in ba and "clap" in bb:
        return True
    return False


def _extract_mood(
    meta: dict[str, Any],
    tags: dict[str, float] | None = None,
    mood_vec: list[float] | None = None,
) -> dict[str, float]:
    """Extract normalized 7-axis mood dict from meta, embeddings.mood_vec, and tags."""
    out: dict[str, float] = {}
    for k in ("energy", "valence", "aggressive", "sad", "happy", "relaxed", "bpm_norm"):
        val = meta.get(k)
        if isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val):
            out[k] = _clamp(val)
    if "bpm_norm" not in out:
        bpm = meta.get("bpm")
        if isinstance(bpm, (int, float)) and not isinstance(bpm, bool) and math.isfinite(bpm) and bpm > 0:
            out["bpm_norm"] = _clamp((float(bpm) - 60.0) / 140.0)
    if mood_vec:
        if len(mood_vec) == 4:
            for idx, k in enumerate(("aggressive", "sad", "happy", "relaxed")):
                if k not in out and math.isfinite(mood_vec[idx]):
                    out[k] = _clamp(mood_vec[idx])
        elif len(mood_vec) >= 7:
            for idx, k in enumerate(MOOD_AXES):
                if k not in out and math.isfinite(mood_vec[idx]):
                    out[k] = _clamp(mood_vec[idx])
    all_tags: dict[str, float] = {}
    if tags:
        all_tags.update(tags)
    for g in _terms(meta.get("genre")):
        all_tags.setdefault(g, 0.7)
    if all_tags:
        for axis, lexicon in _MOOD_TAG_LEXICON.items():
            if axis in out:
                continue
            hits = [
                w
                for t, w in all_tags.items()
                if t in lexicon or any(tok in t for tok in lexicon if len(tok) >= 4)
            ]
            if hits:
                out[axis] = _clamp(0.45 + 0.55 * min(1.0, sum(hits) / max(1.0, len(hits))))
    return out


# ---------------------------------------------------------------------------
# 1-4. Taste Clustering ("Мои вайбы") & 2D Song Map (Pure-Python PCA)
# ---------------------------------------------------------------------------


def _power_iteration_pca_2d(
    vectors: list[dict[str, float]],
    cluster_ids: list[int | None] | None = None,
    seed: int = 42,
    iters: int = 14,
) -> list[tuple[float, float]]:
    """Fast pure-Python 2D PCA via centered sparse power iteration, normalized to [-1, 1]."""
    n = len(vectors)
    if n == 0:
        return []
    if n == 1:
        return [(0.0, 0.0)]

    # Map active feature strings to compact integer indices.
    feat_counts: Counter[str] = Counter()
    for v in vectors:
        for k in v:
            feat_counts[k] += 1
    # Keep features appearing at least once; cap dimension for speed on huge catalogues.
    vocab = [k for k, _ in feat_counts.most_common(4096)]
    if not vocab:
        # Degenerate: place evenly on a circle.
        return [
            (round(0.6 * math.cos(2 * math.pi * i / n), 4), round(0.6 * math.sin(2 * math.pi * i / n), 4))
            for i in range(n)
        ]
    f2i = {k: idx for idx, k in enumerate(vocab)}
    dim = len(vocab)

    rows: list[list[tuple[int, float]]] = []
    mean = [0.0] * dim
    for v in vectors:
        r = [(f2i[k], val) for k, val in v.items() if k in f2i]
        rows.append(r)
        for idx, val in r:
            mean[idx] += val
    inv_n = 1.0 / n
    for j in range(dim):
        mean[j] *= inv_n

    rng = random.Random(seed)

    def _power_vec(orth: list[float] | None = None) -> list[float]:
        w = [rng.gauss(0.0, 1.0) for _ in range(dim)]
        if orth is not None:
            proj = math.sumprod(w, orth)
            w = [a - proj * b for a, b in zip(w, orth)]
        wn = math.hypot(*w)
        if wn <= 1e-12:
            w[0] = 1.0
        else:
            inv = 1.0 / wn
            w = [x * inv for x in w]

        for _ in range(iters):
            mu_dot_w = math.sumprod(mean, w)
            # u = (X - 1*mean^T) w
            u = [0.0] * n
            u_sum = 0.0
            for i, r in enumerate(rows):
                s = -mu_dot_w
                for idx, val in r:
                    s += val * w[idx]
                u[i] = s
                u_sum += s
            # w_new = (X - 1*mean^T)^T u = X^T u - u_sum * mean
            w_new = [-u_sum * m for m in mean]
            for i, r in enumerate(rows):
                ui = u[i]
                if ui:
                    for idx, val in r:
                        w_new[idx] += val * ui
            if orth is not None:
                proj = math.sumprod(w_new, orth)
                w_new = [a - proj * b for a, b in zip(w_new, orth)]
            wn = math.hypot(*w_new)
            if wn <= 1e-12:
                break
            inv = 1.0 / wn
            w = [x * inv for x in w_new]
        return w

    pc1 = _power_vec(None)
    pc2 = _power_vec(pc1)
    mu1 = math.sumprod(mean, pc1)
    mu2 = math.sumprod(mean, pc2)

    raw_x: list[float] = []
    raw_y: list[float] = []
    for r in rows:
        x = -mu1
        y = -mu2
        for idx, val in r:
            x += val * pc1[idx]
            y += val * pc2[idx]
        raw_x.append(x)
        raw_y.append(y)

    # Gentle cluster cohesion pull so clusters are visually legible on the 2D canvas.
    if cluster_ids:
        c_sum_x: defaultdict[int, float] = defaultdict(float)
        c_sum_y: defaultdict[int, float] = defaultdict(float)
        c_cnt: Counter[int] = Counter()
        for i, cid in enumerate(cluster_ids):
            if cid is not None:
                c_sum_x[cid] += raw_x[i]
                c_sum_y[cid] += raw_y[i]
                c_cnt[cid] += 1
        # Give distinct clusters a slight radial separation if PCA collapsed them.
        unique_cids = sorted(c_cnt)
        num_c = max(1, len(unique_cids))
        c_angle = {cid: 2.0 * math.pi * idx / num_c for idx, cid in enumerate(unique_cids)}
        spread_x = max((abs(x) for x in raw_x), default=1.0) or 1.0
        spread_y = max((abs(y) for y in raw_y), default=1.0) or 1.0
        base_r = 0.22 * max(spread_x, spread_y, 0.25)
        for i, cid in enumerate(cluster_ids):
            if cid is not None and c_cnt[cid] > 0:
                cx = c_sum_x[cid] / c_cnt[cid]
                cy = c_sum_y[cid] / c_cnt[cid]
                ang = c_angle[cid]
                raw_x[i] = 0.72 * raw_x[i] + 0.28 * cx + base_r * math.cos(ang)
                raw_y[i] = 0.72 * raw_y[i] + 0.28 * cy + base_r * math.sin(ang)

    # Robust normalization to [-0.95, 0.95] (strictly within [-1, 1]).
    def _scale_axis(vals: list[float]) -> list[float]:
        s = sorted(vals)
        lo = s[int(0.01 * (n - 1))]
        hi = s[int(0.99 * (n - 1))]
        mid = 0.5 * (lo + hi)
        half = max(0.5 * (hi - lo), 1e-6)
        out = [max(-0.98, min(0.98, 0.92 * (v - mid) / half)) for v in vals]
        return out

    xs = _scale_axis(raw_x)
    ys = _scale_axis(raw_y)

    # Deterministic micro-jitter only for exact overlapping points so points stay clickable.
    seen: Counter[tuple[int, int]] = Counter()
    coords: list[tuple[float, float]] = []
    for i, (x, y) in enumerate(zip(xs, ys)):
        bucket = (round(x * 200), round(y * 200))
        occ = seen[bucket]
        seen[bucket] += 1
        if occ > 0:
            ang = 2.399963 * occ + (i % 7) * 0.1
            rad = min(0.06, 0.008 * math.sqrt(occ))
            x = max(-0.99, min(0.99, x + rad * math.cos(ang)))
            y = max(-0.99, min(0.99, y + rad * math.sin(ang)))
        coords.append((round(x, 4), round(y, 4)))
    return coords


def _spherical_kmeans(
    tids: list[int],
    vectors: dict[int, dict[str, float]],
    k: int,
    *,
    seed: int = 42,
    iters: int = 12,
) -> dict[int, int]:
    """Deterministic spherical k-means++ on L2-normalized sparse dicts. Returns tid -> cluster_idx."""
    n = len(tids)
    if n == 0:
        return {}
    k = max(1, min(k, n))
    if k == 1:
        return {tid: 0 for tid in tids}

    rng = random.Random(seed)
    # Prefer tracks with rich features as initial seed candidates.
    rich = [tid for tid in tids if vectors.get(tid)]
    pool = rich if len(rich) >= k else tids

    # k-means++ initialization using cosine distance (1 - dot).
    centers: list[dict[str, float]] = []
    # Pick first center deterministically: richest feature vector (tie-break by tid).
    first_tid = max(pool, key=lambda t: (len(vectors.get(t, {})), -t))
    centers.append(dict(vectors.get(first_tid, {})))
    min_dist = {tid: 1.0 - _sparse_dot(vectors.get(tid, {}), centers[0]) for tid in pool}

    for _ in range(1, k):
        total = sum(max(1e-6, d * d) for d in min_dist.values())
        pick = rng.random() * total
        acc = 0.0
        chosen = pool[-1]
        for tid in pool:
            d = min_dist[tid]
            acc += max(1e-6, d * d)
            if acc >= pick:
                chosen = tid
                break
        c_vec = dict(vectors.get(chosen, {}))
        centers.append(c_vec)
        for tid in pool:
            dist = 1.0 - _sparse_dot(vectors.get(tid, {}), c_vec)
            if dist < min_dist[tid]:
                min_dist[tid] = dist

    assign: dict[int, int] = {}
    for it in range(iters):
        changed = False
        buckets: list[list[int]] = [[] for _ in range(k)]
        # Track previous cluster sizes for mild balance tie-breaking on zero-sim tracks
        prev_counts = Counter(assign.values()) if assign else Counter()
        for tid in tids:
            v = vectors.get(tid, {})
            best_c = -1
            best_sim = 0.0
            if v:
                for ci, cv in enumerate(centers):
                    sim = _sparse_dot(v, cv)
                    if sim > best_sim + 1e-9:
                        best_sim = sim
                        best_c = ci
            if best_c == -1:
                # Disconnected track (zero overlap with all centroids): place in smallest bucket
                best_c = min(range(k), key=lambda ci: (len(buckets[ci]) + prev_counts.get(ci, 0), ci))
            if assign.get(tid) != best_c:
                assign[tid] = best_c
                changed = True
            buckets[best_c].append(tid)

        # Recompute sparse centroids (keep top 96 terms per centroid for speed & sharpness).
        for ci in range(k):
            members = buckets[ci]
            if not members:
                # Re-seed empty cluster from farthest track in largest cluster.
                largest_ci = max(range(k), key=lambda idx: len(buckets[idx]))
                if len(buckets[largest_ci]) > 2:
                    far = min(
                        buckets[largest_ci],
                        key=lambda t: _sparse_dot(vectors.get(t, {}), centers[largest_ci]),
                    )
                    centers[ci] = dict(vectors.get(far, {}))
                continue
            acc_vec: defaultdict[str, float] = defaultdict(float)
            for tid in members:
                for fk, fv in vectors.get(tid, {}).items():
                    acc_vec[fk] += fv
            if len(acc_vec) > 96:
                top_items = nlargest(96, acc_vec.items(), key=lambda kv: abs(kv[1]))
                acc_vec = defaultdict(float, top_items)
            centers[ci] = _l2_normalize_sparse(acc_vec)

        if not changed:
            break

    # Merge tiny clusters when library is large enough.
    if n >= 24 and k > 2:
        min_sz = max(2, min(8, n // 150))
        counts = Counter(assign.values())
        tiny = [ci for ci, cnt in counts.items() if cnt < min_sz]
        keep = [ci for ci, cnt in counts.items() if cnt >= min_sz]
        if tiny and len(keep) >= min(6, k):
            for tid, ci in list(assign.items()):
                if ci in tiny:
                    v = vectors.get(tid, {})
                    assign[tid] = max(keep, key=lambda kc: (_sparse_dot(v, centers[kc]), -counts[kc]))

    # Compact cluster indices 0..m-1.
    used = sorted(set(assign.values()))
    remap = {old: idx for idx, old in enumerate(used)}
    return {tid: remap[ci] for tid, ci in assign.items()}


def _name_cluster(
    cluster_tids: list[int],
    pl_names: dict[int, str],
    pl_sizes: dict[int, int],
    lists_by_track: dict[int, set[int]],
    tags_by_track: dict[int, dict[str, float]],
    track_meta: dict[int, dict[str, Any]],
    track_artist: dict[int, str],
    total_lib: int,
    used_names: set[str],
    fallback_idx: int,
) -> tuple[str, list[str], dict[str, float]]:
    """Auto-name a cluster from strongest themed playlists, top tags, and top artists."""
    c_size = max(1, len(cluster_tids))

    # 1. Strongest overlapping themed playlists.
    pl_hits: Counter[int] = Counter()
    for tid in cluster_tids:
        for pid in lists_by_track.get(tid, ()):
            if not _is_generic_playlist(pl_names.get(pid, ""), pl_sizes.get(pid, 1), total_lib):
                pl_hits[pid] += 1

    ranked_pls: list[tuple[float, int]] = []
    for pid, overlap in pl_hits.items():
        psize = max(1, pl_sizes.get(pid, 1))
        if overlap < 2 and overlap / c_size < 0.4:
            continue
        score = overlap / math.sqrt(c_size * psize)
        ranked_pls.append((score, pid))
    ranked_pls.sort(reverse=True)

    # 2. Top tags & genres.
    tag_scores: Counter[str] = Counter()
    for tid in cluster_tids:
        for t, w in tags_by_track.get(tid, {}).items():
            tag_scores[t] += w
        for g in _terms(track_meta.get(tid, {}).get("genre")):
            tag_scores[g] += 0.75
    top_tags = [t for t, _ in tag_scores.most_common(5)]

    # 3. Top artists.
    artist_counts: Counter[str] = Counter(track_artist[tid] for tid in cluster_tids if track_artist.get(tid))
    top_artists = [a for a, _ in artist_counts.most_common(3)]

    # 4. Aggregate mood.
    mood_sums: defaultdict[str, float] = defaultdict(float)
    mood_cnts: Counter[str] = Counter()
    for tid in cluster_tids:
        m = _extract_mood(track_meta.get(tid, {}), tags_by_track.get(tid))
        for k, v in m.items():
            mood_sums[k] += v
            mood_cnts[k] += 1
    mood = {k: round(mood_sums[k] / mood_cnts[k], 3) for k in MOOD_AXES if mood_cnts[k] > 0}

    # Pick human-readable name.
    name = ""
    if ranked_pls and ranked_pls[0][0] >= 0.30:
        primary = pl_names[ranked_pls[0][1]].strip()
        if (
            len(ranked_pls) >= 2
            and ranked_pls[1][0] >= 0.32
            and _norm(pl_names[ranked_pls[1][1]]) != _norm(primary)
            and len(primary) + len(pl_names[ranked_pls[1][1]]) <= 32
        ):
            name = f"{primary} · {pl_names[ranked_pls[1][1]].strip()}"
        else:
            name = primary
    elif top_tags:
        pretty_tags = [t.title() for t in top_tags[:2]]
        if top_artists and artist_counts[top_artists[0]] >= max(2, int(0.25 * c_size)):
            name = f"{top_artists[0]} · {pretty_tags[0]}"
        else:
            name = " · ".join(pretty_tags)
    elif top_artists:
        if len(top_artists) >= 2 and artist_counts[top_artists[0]] < 0.7 * c_size:
            name = f"{top_artists[0]} · {top_artists[1]}"
        else:
            name = top_artists[0]
    else:
        name = f"Вайб #{fallback_idx}"

    name = name[:60].strip() or f"Вайб #{fallback_idx}"
    base_name = name
    if _norm(name) in used_names:
        suffix = top_tags[0].title() if top_tags else (top_artists[0] if top_artists else str(fallback_idx))
        candidate = f"{base_name} ({suffix})"[:60]
        if _norm(candidate) in used_names:
            candidate = f"{base_name} #{fallback_idx}"[:60]
        name = candidate
    used_names.add(_norm(name))
    return name, top_tags, mood


def build_vibes(db: sqlite3.Connection, *, force: bool = False) -> list[dict[str, Any]]:
    """Auto-cluster user's library (non-candidate tracks) into K=6..14 personal vibes
    and compute 2D song map coordinates `(map_x, map_y)` in `[-1, 1]`.
    """
    if not force and table_exists(db, "clusters"):
        existing_cnt = db.execute("select count(*) from clusters").fetchone()[0]
        if existing_cnt > 0:
            return get_vibes(db)

    has_cand = has_column(db, "tracks", "candidate")
    cand_expr = "coalesce(candidate, 0)" if has_cand else "0"
    all_rows = db.execute(
        f"select id, artist, title, meta, liked, disliked, {cand_expr} from tracks order by id"
    ).fetchall()
    if not all_rows:
        return []

    track_artist: dict[int, str] = {}
    track_artist_norm: dict[int, str] = {}
    track_meta: dict[int, dict[str, Any]] = {}
    lib_tids: list[int] = []
    cand_tids: list[int] = []

    for tid, artist, _title, raw_meta, _liked, disliked, is_cand in all_rows:
        track_artist[tid] = artist
        track_artist_norm[tid] = _norm(artist)
        try:
            track_meta[tid] = json.loads(raw_meta or "{}")
        except (ValueError, TypeError):
            track_meta[tid] = {}
        if is_cand:
            cand_tids.append(tid)
        elif not disliked:
            lib_tids.append(tid)

    if not lib_tids:
        lib_tids = [r[0] for r in all_rows if not r[6]] or [r[0] for r in all_rows]

    total_lib = len(lib_tids)
    all_tids = [r[0] for r in all_rows]

    # Playlists
    pl_names: dict[int, str] = dict(db.execute("select id, name from lists").fetchall())
    lists_by_track: dict[int, set[int]] = defaultdict(set)
    pl_sizes: Counter[int] = Counter()
    for pid, tid in db.execute("select pid, tid from items"):
        lists_by_track[tid].add(pid)
        pl_sizes[pid] += 1

    # Tags & Embeddings & Artist links & Track links
    tags_by_track = load_tags_map(db)
    emb_map = load_embeddings_map(db)

    artist_sim: dict[str, list[tuple[str, float]]] = defaultdict(list)
    if table_exists(db, "artist_links"):
        try:
            for sa, ca, st in db.execute("select seed_artist, cand_artist, strength from artist_links"):
                nsa, nca = _norm(sa), _norm(ca)
                if nsa and nca and nsa != nca:
                    artist_sim[nsa].append((nca, float(st or 0.5)))
                    artist_sim[nca].append((nsa, float(st or 0.5) * 0.8))
        except sqlite3.Error:
            pass

    link_neighbors: dict[int, list[tuple[int, float]]] = defaultdict(list)
    try:
        for s, c_id, st in db.execute("select seed, candidate, strength from links"):
            w = float(st or 0.5)
            link_neighbors[s].append((c_id, w))
            link_neighbors[c_id].append((s, w * 0.8))
    except sqlite3.Error:
        pass

    # Document frequencies for TF-IDF weighting across library
    artist_df: Counter[str] = Counter(track_artist_norm[t] for t in lib_tids)
    tag_df: Counter[str] = Counter()
    for tid in lib_tids:
        seen_tags = set(tags_by_track.get(tid, {}).keys()) | _terms(track_meta[tid].get("genre"))
        for tg in seen_tags:
            tag_df[tg] += 1

    # Determine dominant dense embedding model (if any) so we never mix incompatible spaces.
    model_counts: Counter[str] = Counter()
    for tid in lib_tids:
        e = emb_map.get(tid)
        if e and e["vec"]:
            model_counts[e["model"]] += 1
    dom_emb_model = model_counts.most_common(1)[0][0] if model_counts else ""

    # Build L2-normalized sparse feature vectors for all tracks (library + candidates)
    feat_vecs: dict[int, dict[str, float]] = {}
    for tid in all_tids:
        fv: dict[str, float] = {}
        # 1. Playlist co-membership (weighted 1/sqrt(len), generic Favorites downweighted)
        for pid in lists_by_track.get(tid, ()):
            pw = _playlist_weight(pl_names.get(pid, ""), pl_sizes.get(pid, 1), total_lib)
            fv[f"pl:{pid}"] = 2.0 * pw

        # 2. Artist + similar artists
        na = track_artist_norm[tid]
        if na:
            idf_a = math.log((total_lib + 1.0) / (artist_df.get(na, 0) + 1.0)) + 0.5
            fv[f"ar:{na}"] = 0.65 * min(3.0, idf_a)
            for sim_a, st in artist_sim.get(na, ())[:8]:
                key = f"ar:{sim_a}"
                fv[key] = max(fv.get(key, 0.0), 0.28 * st)

        # 3. Tags + Genres (TF-IDF)
        meta = track_meta[tid]
        merged_tags = dict(tags_by_track.get(tid, {}))
        for g in _terms(meta.get("genre")):
            merged_tags[g] = max(merged_tags.get(g, 0.0), 0.85)
        for tg, tw in merged_tags.items():
            idf_t = math.log((total_lib + 1.0) / (tag_df.get(tg, 0) + 1.0)) + 0.5
            fv[f"tg:{tg}"] = 0.85 * tw * min(3.5, idf_t)

        # 4. Album cue
        alb = _norm(meta.get("album"))
        if alb:
            fv[f"al:{alb}"] = 0.30

        # 5. Track links (propagate artists/playlists of strong neighbors weakly)
        for nb, st in link_neighbors.get(tid, ())[:6]:
            if nb in track_artist_norm:
                nb_a = track_artist_norm[nb]
                fv[f"ar:{nb_a}"] = max(fv.get(f"ar:{nb_a}", 0.0), 0.22 * st)
                for pid in lists_by_track.get(nb, ()):
                    if not _is_generic_playlist(pl_names.get(pid, ""), pl_sizes.get(pid, 1), total_lib):
                        pw = _playlist_weight(pl_names.get(pid, ""), pl_sizes.get(pid, 1), total_lib)
                        fv[f"pl:{pid}"] = max(fv.get(f"pl:{pid}", 0.0), 0.45 * st * pw)

        # 6. Embeddings (`embeddings.vec` float16 BLOB, or fallback `meta.vector`)
        e = emb_map.get(tid)
        dense_vec: list[float] | None = None
        if e and e["vec"] and e["model"] == dom_emb_model:
            dense_vec = e["vec"]
        elif not dom_emb_model and isinstance(meta.get("vector"), list) and meta["vector"]:
            dense_vec = meta["vector"]
        if dense_vec:
            dn = math.hypot(*dense_vec)
            if dn > 1e-12:
                scale = 1.15 / dn
                for d_idx, d_val in enumerate(dense_vec[:128]):
                    if abs(d_val) > 1e-4:
                        fv[f"ev:{d_idx}"] = d_val * scale

        # 7. Mood / decade
        for mk in ("energy", "valence"):
            if isinstance(meta.get(mk), (int, float)):
                fv[f"md:{mk}"] = 0.40 * (float(meta[mk]) - 0.5)
        yr = meta.get("year")
        if isinstance(yr, int) and yr >= 1900:
            fv[f"dec:{(yr // 10) * 10}"] = 0.18

        feat_vecs[tid] = _l2_normalize_sparse(fv)

    # Choose K in [6, 14] (clamped to N when library is tiny).
    themed_pls = [
        pid
        for pid, sz in pl_sizes.items()
        if sz >= 4 and not _is_generic_playlist(pl_names.get(pid, ""), sz, total_lib)
    ]
    if total_lib <= 6:
        k = total_lib
    elif total_lib < 30:
        k = 6
    else:
        by_size = round(math.sqrt(total_lib / 24.0))
        by_pls = round(4.0 + 0.35 * len(themed_pls)) if themed_pls else by_size
        k = max(6, min(14, max(by_size, by_pls), total_lib // 3))

    lib_assign = _spherical_kmeans(lib_tids, feat_vecs, k)

    # Group library tracks by raw cluster index
    raw_groups: defaultdict[int, list[int]] = defaultdict(list)
    for tid, ci in lib_assign.items():
        raw_groups[ci].append(tid)

    # Preserve existing user_named=1 clusters by Jaccard overlap
    preserved: dict[int, tuple[int, str]] = {}  # raw_ci -> (old_cid, old_name)
    used_cids: set[int] = set()
    used_names: set[str] = set()
    if table_exists(db, "clusters") and table_exists(db, "embeddings"):
        try:
            named_rows = db.execute(
                "select id, name from clusters where user_named=1"
            ).fetchall()
            if named_rows:
                old_members: dict[int, set[int]] = defaultdict(set)
                for tid, cid in db.execute(
                    "select tid, cluster_id from embeddings where cluster_id is not null"
                ):
                    old_members[cid].add(tid)
                pairs: list[tuple[float, int, int, str]] = []
                for old_cid, old_name in named_rows:
                    om = old_members.get(old_cid, set())
                    if not om:
                        continue
                    for raw_ci, members in raw_groups.items():
                        ms = set(members)
                        inter = len(om & ms)
                        if inter == 0:
                            continue
                        jacc = inter / len(om | ms)
                        if jacc >= 0.20:
                            pairs.append((jacc, raw_ci, old_cid, old_name))
                pairs.sort(reverse=True)
                matched_old: set[int] = set()
                for _jacc, raw_ci, old_cid, old_name in pairs:
                    if raw_ci in preserved or old_cid in matched_old:
                        continue
                    preserved[raw_ci] = (old_cid, old_name)
                    matched_old.add(old_cid)
                    used_cids.add(old_cid)
                    used_names.add(_norm(old_name))
        except sqlite3.Error:
            pass

    # Assign final cluster IDs & auto-names
    next_cid = 1
    raw_to_final: dict[int, int] = {}
    cluster_records: list[dict[str, Any]] = []
    cluster_sparse_centroids: dict[int, dict[str, float]] = {}

    for order_idx, (raw_ci, members) in enumerate(
        sorted(raw_groups.items(), key=lambda kv: (-len(kv[1]), kv[0])), start=1
    ):
        if raw_ci in preserved:
            cid, name = preserved[raw_ci]
            user_named = True
            _, top_tags, mood = _name_cluster(
                members,
                pl_names,
                pl_sizes,
                lists_by_track,
                tags_by_track,
                track_meta,
                track_artist,
                total_lib,
                set(used_names),
                order_idx,
            )
        else:
            while next_cid in used_cids:
                next_cid += 1
            cid = next_cid
            used_cids.add(cid)
            user_named = False
            name, top_tags, mood = _name_cluster(
                members,
                pl_names,
                pl_sizes,
                lists_by_track,
                tags_by_track,
                track_meta,
                track_artist,
                total_lib,
                used_names,
                order_idx,
            )
        raw_to_final[raw_ci] = cid

        # Sparse centroid (for assigning candidates + multi-interest)
        sc: defaultdict[str, float] = defaultdict(float)
        for tid in members:
            for fk, fv in feat_vecs.get(tid, {}).items():
                sc[fk] += fv
        cluster_sparse_centroids[cid] = _l2_normalize_sparse(sc)

        # Dense centroid (if embeddings exist)
        centroid_blob = b""
        if dom_emb_model:
            d_vecs = [
                emb_map[t]["vec"]
                for t in members
                if t in emb_map and emb_map[t]["model"] == dom_emb_model and emb_map[t]["vec"]
            ]
            if d_vecs:
                d_len = len(d_vecs[0])
                mean_d = [sum(v[j] for v in d_vecs) / len(d_vecs) for j in range(d_len)]
                dn = math.hypot(*mean_d)
                if dn > 1e-12:
                    mean_d = [x / dn for x in mean_d]
                centroid_blob = pack_f16(mean_d)

        cluster_records.append(
            {
                "id": cid,
                "name": name,
                "user_named": user_named,
                "count": len(members),
                "tags": top_tags,
                "mood": mood,
                "tracks": sorted(members),
                "_centroid_blob": centroid_blob,
            }
        )

    # Assign final cluster_id for every track (candidates get nearest library cluster)
    final_cluster: dict[int, int | None] = {}
    for tid in lib_tids:
        final_cluster[tid] = raw_to_final[lib_assign[tid]]
    for tid in all_tids:
        if tid not in final_cluster:
            fv = feat_vecs.get(tid, {})
            if fv and cluster_sparse_centroids:
                best_cid = max(
                    cluster_sparse_centroids,
                    key=lambda c_id: _sparse_dot(fv, cluster_sparse_centroids[c_id]),
                )
                final_cluster[tid] = best_cid
            else:
                final_cluster[tid] = cluster_records[0]["id"] if cluster_records else None

    # Compute 2D map coordinates via pure-Python PCA (preserve external `umap:` coords!)
    pca_coords = _power_iteration_pca_2d(
        [feat_vecs.get(tid, {}) for tid in all_tids],
        [final_cluster.get(tid) for tid in all_tids],
    )
    coords_by_tid: dict[int, tuple[float, float]] = {}
    for tid, (mx, my) in zip(all_tids, pca_coords):
        existing = emb_map.get(tid)
        if (
            existing
            and str(existing.get("model", "")).lower().startswith("umap:")
            and existing.get("map_x") is not None
            and existing.get("map_y") is not None
        ):
            coords_by_tid[tid] = (float(existing["map_x"]), float(existing["map_y"]))
        else:
            coords_by_tid[tid] = (mx, my)

    # Persist to `clusters` and `embeddings` tables (gracefully skip writes if read-only DB)
    now = time.time()
    can_write = _ensure_local_table(db, "clusters") and _ensure_local_table(db, "embeddings")
    if can_write:
        try:
            db.execute("delete from clusters")
            db.executemany(
                "insert into clusters(id, name, user_named, tags, mood, centroid, updated) values(?,?,?,?,?,?,?)",
                [
                    (
                        r["id"],
                        r["name"],
                        int(r["user_named"]),
                        json.dumps(r["tags"], ensure_ascii=False),
                        json.dumps(r["mood"], ensure_ascii=False),
                        r["_centroid_blob"] or None,
                        now,
                    )
                    for r in cluster_records
                ],
            )
            for tid in all_tids:
                mx, my = coords_by_tid[tid]
                cid = final_cluster.get(tid)
                existing = emb_map.get(tid)
                if existing is not None:
                    if str(existing.get("model", "")).lower().startswith("umap:") and existing.get("map_x") is not None:
                        db.execute(
                            "update embeddings set cluster_id=?, updated=? where tid=?",
                            (cid, now, tid),
                        )
                    else:
                        db.execute(
                            "update embeddings set map_x=?, map_y=?, cluster_id=?, updated=? where tid=?",
                            (mx, my, cid, now, tid),
                        )
                else:
                    db.execute(
                        """insert into embeddings(tid, model, dim, vec, mood_vec, map_x, map_y, cluster_id, updated)
                           values(?, 'tfidf-pca', 0, null, null, ?, ?, ?, ?)""",
                        (tid, mx, my, cid, now),
                    )
        except sqlite3.Error:
            pass

    cluster_records.sort(key=lambda r: (-r["count"], r["id"]))
    return [
        {
            "id": r["id"],
            "name": r["name"],
            "user_named": bool(r["user_named"]),
            "count": r["count"],
            "tags": r["tags"],
            "mood": r["mood"],
            "tracks": r["tracks"],
        }
        for r in cluster_records
    ]


def get_vibes(db: sqlite3.Connection) -> list[dict[str, Any]]:
    """Read saved clusters; lazily calls `build_vibes` if empty and tracks exist."""
    if not table_exists(db, "clusters"):
        has_tracks = db.execute("select 1 from tracks limit 1").fetchone() is not None
        return build_vibes(db) if has_tracks else []

    rows = db.execute(
        "select id, name, user_named, tags, mood from clusters order by id"
    ).fetchall()
    if not rows:
        has_tracks = db.execute("select 1 from tracks limit 1").fetchone() is not None
        return build_vibes(db) if has_tracks else []

    has_cand = has_column(db, "tracks", "candidate")
    cand_filter = "and coalesce(t.candidate, 0) = 0" if has_cand else ""
    members: dict[int, list[int]] = defaultdict(list)
    if table_exists(db, "embeddings"):
        for tid, cid in db.execute(
            f"""select e.tid, e.cluster_id
                from embeddings e
                join tracks t on t.id = e.tid
                where e.cluster_id is not null and t.disliked = 0 {cand_filter}
                order by e.tid"""
        ):
            members[cid].append(tid)

    vibes: list[dict[str, Any]] = []
    for cid, name, user_named, raw_tags, raw_mood in rows:
        try:
            tags = json.loads(raw_tags or "[]")
        except (ValueError, TypeError):
            tags = []
        try:
            mood = json.loads(raw_mood or "{}")
        except (ValueError, TypeError):
            mood = {}
        tlist = members.get(cid, [])
        vibes.append(
            {
                "id": int(cid),
                "name": str(name),
                "user_named": bool(user_named),
                "count": len(tlist),
                "tags": list(tags),
                "mood": dict(mood),
                "tracks": tlist,
            }
        )
    vibes.sort(key=lambda r: (-r["count"], r["id"]))
    return vibes


def rename_vibe(db: sqlite3.Connection, cluster_id: int, name: str) -> dict[str, Any]:
    """Update cluster name and mark `user_named=1`."""
    clean = str(name or "").strip()[:80]
    if not clean:
        raise ValueError("Введи название вайба")
    if not table_exists(db, "clusters"):
        raise ValueError("Вайб не найден")
    cur = db.execute(
        "update clusters set name=?, user_named=1, updated=? where id=?",
        (clean, time.time(), int(cluster_id)),
    )
    if cur.rowcount == 0:
        raise ValueError("Вайб не найден")
    for v in get_vibes(db):
        if v["id"] == int(cluster_id):
            return v
    raise ValueError("Вайб не найден")


def get_map_points(db: sqlite3.Connection) -> dict[str, Any]:
    """Return 2D song map points and cluster legend metadata."""
    has_tracks = db.execute("select 1 from tracks limit 1").fetchone() is not None
    if not has_tracks:
        return {"points": [], "clusters": []}

    need_build = False
    if not table_exists(db, "clusters") or not table_exists(db, "embeddings"):
        need_build = True
    else:
        c_cnt = db.execute("select count(*) from clusters").fetchone()[0]
        m_cnt = db.execute(
            "select count(*) from embeddings where map_x is not null and map_y is not null"
        ).fetchone()[0]
        if c_cnt == 0 or m_cnt == 0:
            need_build = True

    if need_build:
        build_vibes(db)

    vibes = get_vibes(db)
    clusters_out = [
        {"id": v["id"], "name": v["name"], "count": v["count"], "color_idx": idx}
        for idx, v in enumerate(vibes)
    ]

    has_cand = has_column(db, "tracks", "candidate")
    cand_expr = "coalesce(t.candidate, 0)" if has_cand else "0"
    has_emb = table_exists(db, "embeddings")
    if has_emb:
        rows = db.execute(
            f"""select t.id, t.artist, t.title, t.liked, t.path, t.stream, t.meta, {cand_expr},
                       e.map_x, e.map_y, e.cluster_id
                from tracks t
                left join embeddings e on e.tid = t.id
                where t.disliked = 0
                order by t.id"""
        ).fetchall()
    else:
        rows = db.execute(
            f"""select id, artist, title, liked, path, stream, meta, {cand_expr},
                       null, null, null
                from tracks where disliked = 0 order by id"""
        ).fetchall()

    points = []
    for tid, artist, title, liked, path, stream, raw_meta, cand, mx, my, cid in rows:
        try:
            m = json.loads(raw_meta or "{}")
        except (ValueError, TypeError):
            m = {}
        x = float(mx) if mx is not None else 0.0
        y = float(my) if my is not None else 0.0
        energy = float(m["energy"]) if isinstance(m.get("energy"), (int, float)) else None
        valence = float(m["valence"]) if isinstance(m.get("valence"), (int, float)) else None
        points.append(
            {
                "id": int(tid),
                "artist": artist,
                "title": title,
                "x": round(max(-1.0, min(1.0, x)), 4),
                "y": round(max(-1.0, min(1.0, y)), 4),
                "cluster_id": int(cid) if cid is not None else None,
                "liked": bool(liked),
                "playable": bool(path or stream),
                "energy": round(energy, 3) if energy is not None else None,
                "valence": round(valence, 3) if valence is not None else None,
                "candidate": bool(cand),
            }
        )

    return {"points": points, "clusters": clusters_out}


# ---------------------------------------------------------------------------
# 5. Rocchio Contrastive Session Steering & Live Vibe Summary
# ---------------------------------------------------------------------------


class SessionSteering:
    """Rocchio contrastive attractor (u+) / repeller (u-) over embeddings, tags, artists, mood."""

    def __init__(
        self,
        *,
        active: bool,
        strength: float,
        pos_artists: dict[str, float],
        neg_artists: dict[str, float],
        pos_tags: dict[str, float],
        neg_tags: dict[str, float],
        pos_mood: dict[str, float],
        neg_mood: dict[str, float],
        pos_emb: list[float] | None,
        neg_emb: list[float] | None,
        emb_model: str,
        pos_tids: dict[int, float],
        neg_tids: dict[int, float],
        summary_dict: dict[str, Any],
    ):
        self.active = active
        self.strength = strength
        self.pos_artists = pos_artists
        self.neg_artists = neg_artists
        self.pos_tags = pos_tags
        self.neg_tags = neg_tags
        self.pos_mood = pos_mood
        self.neg_mood = neg_mood
        self.pos_emb = pos_emb
        self.neg_emb = neg_emb
        self.emb_model = emb_model
        self.pos_tids = pos_tids
        self.neg_tids = neg_tids
        self._summary = summary_dict

    def summary(self) -> dict[str, Any]:
        return dict(self._summary)

    def score_delta(
        self,
        tid: int,
        artist_norm: str,
        meta: dict[str, Any],
        tags: dict[str, float] | None = None,
        emb: list[float] | None = None,
        emb_model: str = "",
        sound_sims: dict[int, float | None] | None = None,
        mood_vec: list[float] | None = None,
    ) -> float:
        """Signed contrastive score delta (>0 attracts toward u+, <0 repels toward u-)."""
        if not self.active:
            return 0.0

        delta = 0.0
        # Direct track match (keeps context_without_history & direct reactions sharp)
        if tid in self.pos_tids:
            delta += 1.0 * self.pos_tids[tid]
        if tid in self.neg_tids:
            delta -= 1.0 * self.neg_tids[tid]

        # Artist attractor / repeller
        if artist_norm in self.pos_artists:
            delta += 0.85 * self.pos_artists[artist_norm]
        if artist_norm in self.neg_artists:
            delta -= 0.85 * self.neg_artists[artist_norm]

        # Tag / genre contrastive cosine
        cand_tags: dict[str, float] = {}
        if tags:
            cand_tags.update(tags)
        for g in _terms(meta.get("genre")):
            cand_tags.setdefault(g, 0.8)
        if cand_tags:
            cand_norm = _l2_normalize_sparse(cand_tags)
            if self.pos_tags:
                delta += 0.90 * _sparse_dot(cand_norm, self.pos_tags)
            if self.neg_tags:
                delta -= 0.80 * _sparse_dot(cand_norm, self.neg_tags)

        # Embedding contrastive cosine (supports CLAP/EffNet and umap:* prefixed models)
        vec = emb if (emb and _compatible_emb_model(emb_model, self.emb_model)) else None
        if vec is None and not self.emb_model and isinstance(meta.get("vector"), list):
            vec = meta["vector"]
        if vec:
            if self.pos_emb and len(vec) == len(self.pos_emb):
                sim_p = _dense_cosine(vec, self.pos_emb)
                if sim_p is not None:
                    delta += 1.05 * (sim_p - 0.35)
            if self.neg_emb and len(vec) == len(self.neg_emb):
                sim_n = _dense_cosine(vec, self.neg_emb)
                if sim_n is not None:
                    delta -= 0.90 * max(0.0, sim_n - 0.35)
        elif sound_sims:
            for j, w in self.pos_tids.items():
                s = sound_sims.get(j)
                if s is not None:
                    delta += 0.75 * w * (s - 0.4)
            for j, w in self.neg_tids.items():
                s = sound_sims.get(j)
                if s is not None:
                    delta -= 0.75 * w * max(0.0, s - 0.4)

        # Full 7-axis mood_vec contrastive alignment (aggressive, sad, happy, relaxed, energy, valence, bpm_norm)
        cand_mood = _extract_mood(meta, tags, mood_vec)
        if cand_mood:
            m_pos_sum, m_pos_cnt = 0.0, 0
            for ax, target in self.pos_mood.items():
                if ax in cand_mood:
                    m_pos_sum += 1.0 - 2.0 * abs(cand_mood[ax] - target)
                    m_pos_cnt += 1
            if m_pos_cnt:
                delta += 0.80 * (m_pos_sum / m_pos_cnt)

            m_neg_sum, m_neg_cnt = 0.0, 0
            for ax, avoid in self.neg_mood.items():
                if ax in cand_mood:
                    closeness = max(0.0, 1.0 - 2.0 * abs(cand_mood[ax] - avoid))
                    m_neg_sum += closeness
                    m_neg_cnt += 1
            if m_neg_cnt:
                delta -= 0.70 * (m_neg_sum / m_neg_cnt)

        return delta


def build_session_steering(
    db: sqlite3.Connection,
    context: list[tuple[int, float]],
    *,
    decay: float = 0.65,
) -> SessionSteering:
    """Build Rocchio contrastive steering vectors (u+, u-) and Russian UI vibe badge."""
    clean_ctx = [(int(tid), float(val)) for tid, val in (context or []) if abs(float(val)) > 1e-6]
    if not clean_ctx:
        empty_summary = {"active": False, "strength": 0.0, "boost": [], "avoid": [], "label": ""}
        return SessionSteering(
            active=False,
            strength=0.0,
            pos_artists={},
            neg_artists={},
            pos_tags={},
            neg_tags={},
            pos_mood={},
            neg_mood={},
            pos_emb=None,
            neg_emb=None,
            emb_model="",
            pos_tids={},
            neg_tids={},
            summary_dict=empty_summary,
        )

    tids = list({tid for tid, _ in clean_ctx})
    placeholders = ",".join("?" * len(tids))
    track_rows = {
        r[0]: (r[1], r[2])
        for r in db.execute(
            f"select id, artist, meta from tracks where id in ({placeholders})", tuple(tids)
        )
    }
    valid_ctx = [(tid, val) for tid, val in clean_ctx if tid in track_rows]
    if not valid_ctx:
        empty_summary = {"active": False, "strength": 0.0, "boost": [], "avoid": [], "label": ""}
        return SessionSteering(
            active=False,
            strength=0.0,
            pos_artists={},
            neg_artists={},
            pos_tags={},
            neg_tags={},
            pos_mood={},
            neg_mood={},
            pos_emb=None,
            neg_emb=None,
            emb_model="",
            pos_tids={},
            neg_tids={},
            summary_dict=empty_summary,
        )

    # Load tags & embeddings only for context tracks
    ctx_tags: dict[int, dict[str, float]] = defaultdict(dict)
    if table_exists(db, "track_tags"):
        try:
            for tid, tag, weight in db.execute(
                f"select tid, tag, weight from track_tags where tid in ({placeholders})", tuple(tids)
            ):
                nt = _norm(tag)
                if nt:
                    ctx_tags[tid][nt] = max(ctx_tags[tid].get(nt, 0.0), float(weight or 0.5))
        except sqlite3.Error:
            pass

    ctx_emb: dict[int, tuple[str, list[float], list[float]]] = {}
    if table_exists(db, "embeddings"):
        try:
            for tid, model, dim, vec, mood_vec in db.execute(
                f"select tid, model, dim, vec, mood_vec from embeddings where tid in ({placeholders})",
                tuple(tids),
            ):
                ctx_emb[tid] = (model or "", unpack_f16(vec, dim), unpack_f16(mood_vec))
        except sqlite3.Error:
            pass

    # Dynamic session strength: ramps 0.20 (1 reaction) -> 0.44 (2) -> 0.68 (3+)
    n_reactions = len(valid_ctx)
    strength = round(min(0.68, 0.20 + 0.24 * (n_reactions - 1)), 3)

    pos_artists: defaultdict[str, float] = defaultdict(float)
    neg_artists: defaultdict[str, float] = defaultdict(float)
    artist_display: dict[str, str] = {}
    pos_tags_raw: defaultdict[str, float] = defaultdict(float)
    neg_tags_raw: defaultdict[str, float] = defaultdict(float)
    pos_mood_sum: defaultdict[str, float] = defaultdict(float)
    pos_mood_w: defaultdict[str, float] = defaultdict(float)
    neg_mood_sum: defaultdict[str, float] = defaultdict(float)
    neg_mood_w: defaultdict[str, float] = defaultdict(float)
    pos_tids: defaultdict[int, float] = defaultdict(float)
    neg_tids: defaultdict[int, float] = defaultdict(float)

    # Determine dominant embedding model among context tracks (ignoring optional umap: prefix)
    emb_models = Counter(_base_model(m) for m, v, _ in ctx_emb.values() if v)
    dom_model = emb_models.most_common(1)[0][0] if emb_models else ""
    pos_emb_acc: list[float] | None = None
    neg_emb_acc: list[float] | None = None

    total_len = len(valid_ctx)
    for idx, (tid, val) in enumerate(valid_ctx):
        age = total_len - 1 - idx
        w = abs(val) * (decay**age)
        artist, raw_meta = track_rows[tid]
        na = _norm(artist)
        artist_display[na] = artist
        try:
            meta = json.loads(raw_meta or "{}")
        except (ValueError, TypeError):
            meta = {}

        t_tags = dict(ctx_tags.get(tid, {}))
        for g in _terms(meta.get("genre")):
            t_tags[g] = max(t_tags.get(g, 0.0), 0.85)

        e_info = ctx_emb.get(tid)
        m_vec = e_info[2] if e_info else None
        mood = _extract_mood(meta, t_tags, m_vec)

        vec: list[float] | None = None
        if e_info and e_info[1] and _compatible_emb_model(e_info[0], dom_model):
            vec = e_info[1]
        elif not dom_model and isinstance(meta.get("vector"), list) and meta["vector"]:
            vec = meta["vector"]

        if val > 0:
            pos_tids[tid] += w
            if na:
                pos_artists[na] += w
            for tg, tw in t_tags.items():
                pos_tags_raw[tg] += w * tw
            for ax, mv in mood.items():
                pos_mood_sum[ax] += w * mv
                pos_mood_w[ax] += w
            if vec:
                if pos_emb_acc is None:
                    pos_emb_acc = [w * x for x in vec]
                elif len(vec) == len(pos_emb_acc):
                    pos_emb_acc = [a + w * b for a, b in zip(pos_emb_acc, vec)]
        else:
            neg_tids[tid] += w
            if na:
                neg_artists[na] += w
            for tg, tw in t_tags.items():
                neg_tags_raw[tg] += w * tw
            for ax, mv in mood.items():
                neg_mood_sum[ax] += w * mv
                neg_mood_w[ax] += w
            if vec:
                if neg_emb_acc is None:
                    neg_emb_acc = [w * x for x in vec]
                elif len(vec) == len(neg_emb_acc):
                    neg_emb_acc = [a + w * b for a, b in zip(neg_emb_acc, vec)]

    pos_mood = {ax: pos_mood_sum[ax] / pos_mood_w[ax] for ax in pos_mood_w if pos_mood_w[ax] > 0}
    neg_mood = {ax: neg_mood_sum[ax] / neg_mood_w[ax] for ax in neg_mood_w if neg_mood_w[ax] > 0}

    def _norm_vec(v: list[float] | None) -> list[float] | None:
        if not v:
            return None
        vn = math.hypot(*v)
        return [x / vn for x in v] if vn > 1e-12 else None

    pos_emb = _norm_vec(pos_emb_acc)
    neg_emb = _norm_vec(neg_emb_acc)
    pos_tags = _l2_normalize_sparse(pos_tags_raw)
    neg_tags = _l2_normalize_sparse(neg_tags_raw)

    # Normalize artist weights so max is <= 1.0
    max_pa = max(pos_artists.values(), default=1.0) or 1.0
    max_na = max(neg_artists.values(), default=1.0) or 1.0
    pos_artists_n = {k: v / max_pa for k, v in pos_artists.items()}
    neg_artists_n = {k: v / max_na for k, v in neg_artists.items()}

    # Build human-readable Russian boost/avoid tokens and short label for UI badge
    boost: list[str] = []
    avoid: list[str] = []

    # 1. Contrastive mood cues across all 7 MOOD_AXES
    mood_deltas: list[tuple[float, str]] = []
    for ax in ("aggressive", "sad", "energy", "happy", "relaxed", "valence", "bpm_norm"):
        p_val = pos_mood.get(ax)
        n_val = neg_mood.get(ax)
        if p_val is not None and n_val is not None:
            diff = p_val - n_val
            if abs(diff) >= 0.14:
                mood_deltas.append((diff, ax))
        elif p_val is not None and p_val >= 0.62:
            mood_deltas.append((p_val - 0.5, ax))
        elif n_val is not None and n_val >= 0.62:
            mood_deltas.append((-(n_val - 0.5), ax))
    mood_deltas.sort(key=lambda kv: abs(kv[0]), reverse=True)
    for diff, ax in mood_deltas:
        if diff > 0 and len(boost) < 2:
            lbl = _MOOD_RU_BOOST[ax]
            if lbl not in boost:
                boost.append(lbl)
        elif diff < 0 and len(avoid) < 2:
            lbl = _MOOD_RU_AVOID[ax]
            if lbl not in avoid:
                avoid.append(lbl)

    # 2. Contrastive tags
    all_tag_keys = set(pos_tags_raw) | set(neg_tags_raw)
    tag_diffs = [
        (pos_tags_raw.get(t, 0.0) - 0.9 * neg_tags_raw.get(t, 0.0), t) for t in all_tag_keys
    ]
    for diff, t in sorted(tag_diffs, reverse=True):
        if diff > 0.15 and len(boost) < 3:
            lbl = t.title()
            if lbl not in boost:
                boost.append(lbl)
    for diff, t in sorted(tag_diffs):
        if diff < -0.15 and len(avoid) < 3:
            lbl = t.title()
            if lbl not in avoid:
                avoid.append(lbl)

    # 3. Fallback to artists if tags/mood didn't produce cues
    if not boost and pos_artists:
        for na, _ in sorted(pos_artists.items(), key=lambda kv: -kv[1])[:2]:
            boost.append(artist_display.get(na, na))
    if not avoid and neg_artists:
        for na, _ in sorted(neg_artists.items(), key=lambda kv: -kv[1])[:2]:
            avoid.append(artist_display.get(na, na))

    parts: list[str] = []
    if boost:
        parts.append(f"{boost[0]} ↑")
    if avoid:
        parts.append(f"{avoid[0]} ↓")
    label = f"Вайб: {' · '.join(parts)}" if parts else "Вайб: Живая настройка"

    summary_dict = {
        "active": True,
        "strength": strength,
        "boost": boost[:3],
        "avoid": avoid[:3],
        "label": label,
    }
    return SessionSteering(
        active=True,
        strength=strength,
        pos_artists=pos_artists_n,
        neg_artists=neg_artists_n,
        pos_tags=pos_tags,
        neg_tags=neg_tags,
        pos_mood=pos_mood,
        neg_mood=neg_mood,
        pos_emb=pos_emb,
        neg_emb=neg_emb,
        emb_model=dom_model,
        pos_tids=dict(pos_tids),
        neg_tids=dict(neg_tids),
        summary_dict=summary_dict,
    )


def session_vibe_summary(db: sqlite3.Connection, context: list[tuple[int, float]]) -> dict[str, Any]:
    """Compute Rocchio contrastive session vibe summary for UI badge."""
    return build_session_steering(db, context).summary()


# ---------------------------------------------------------------------------
# 6. Personalized PageRank (Sparse Multi-Relation Graph, 12 iterations <20ms)
# ---------------------------------------------------------------------------


class PersonalizedPageRank:
    """Sparse Personalized PageRank over:
    - track <-> playlist (weighted 1/sqrt(len), generic favorites downweighted)
    - track <-> artist <-> similar_artist (`artist_links`)
    - bidirectional `links`
    - track <-> tag (TF-IDF from `track_tags` + `meta.genre`)
    - track <-> album (when album has >= 2 tracks)
    """

    def __init__(
        self,
        db: sqlite3.Connection,
        *,
        alpha: float = 0.22,
        iterations: int = 12,
    ):
        self.alpha = float(alpha)
        self.iterations = int(iterations)
        self._tid_to_node: dict[int, int] = {}
        self._node_to_tid: dict[int, int] = {}
        self._adj: list[list[tuple[int, float]]] = []
        self._build(db)

    def _get_node(self, node_map: dict[Any, int], key: Any) -> int:
        idx = node_map.get(key)
        if idx is None:
            idx = len(self._adj)
            node_map[key] = idx
            self._adj.append([])
        return idx

    def _build(self, db: sqlite3.Connection) -> None:
        node_map: dict[Any, int] = {}
        raw_edges: list[dict[int, float]] = []

        def _node(key: Any) -> int:
            idx = node_map.get(key)
            if idx is None:
                idx = len(raw_edges)
                node_map[key] = idx
                raw_edges.append({})
            return idx

        def _add_edge(u: int, v: int, w: float) -> None:
            if w <= 0 or u == v:
                return
            raw_edges[u][v] = raw_edges[u].get(v, 0.0) + w

        # 1. Tracks, artists, albums, inline genres
        rows = db.execute(
            "select id, artist, json_extract(meta, '$.album'), json_extract(meta, '$.genre') from tracks"
        ).fetchall()
        total_tracks = len(rows)
        if not total_tracks:
            return

        album_counts: Counter[str] = Counter()
        track_albums: dict[int, str] = {}
        track_genres: dict[int, set[str]] = {}
        tag_df: Counter[str] = Counter()

        for tid, artist, album, genre in rows:
            t_node = _node(("t", tid))
            self._tid_to_node[tid] = t_node
            self._node_to_tid[t_node] = tid
            na = _norm(artist)
            if na:
                a_node = _node(("a", na))
                _add_edge(t_node, a_node, 1.0)
                _add_edge(a_node, t_node, 1.0)
            nalb = _norm(album)
            if nalb:
                alb_key = f"{na}\n{nalb}"
                album_counts[alb_key] += 1
                track_albums[tid] = alb_key
            gs = _terms(genre)
            if gs:
                track_genres[tid] = gs
                for g in gs:
                    tag_df[g] += 1

        # Add album edges only for multi-track albums
        for tid, alb_key in track_albums.items():
            cnt = album_counts[alb_key]
            if cnt >= 2:
                t_node = self._tid_to_node[tid]
                al_node = _node(("al", alb_key))
                w = 0.7 / math.sqrt(cnt)
                _add_edge(t_node, al_node, w)
                _add_edge(al_node, t_node, w)

        # 2. Playlists (weighted 1/sqrt(len), generic giant Favorites downweighted)
        pl_names = dict(db.execute("select id, name from lists").fetchall())
        pl_items: dict[int, list[int]] = defaultdict(list)
        for pid, tid in db.execute("select pid, tid from items"):
            if tid in self._tid_to_node:
                pl_items[pid].append(tid)
        for pid, tids in pl_items.items():
            if len(tids) < 2:
                continue
            pw = _playlist_weight(pl_names.get(pid, ""), len(tids), total_tracks)
            # Scale playlist edges prominently so themed playlists bridge tracks strongly
            edge_w = 2.2 * pw
            p_node = _node(("p", pid))
            for tid in tids:
                t_node = self._tid_to_node[tid]
                _add_edge(t_node, p_node, edge_w)
                _add_edge(p_node, t_node, edge_w)

        # 3. Bidirectional `links`
        for s_tid, c_tid, strength in db.execute("select seed, candidate, strength from links"):
            u = self._tid_to_node.get(s_tid)
            v = self._tid_to_node.get(c_tid)
            if u is not None and v is not None and u != v:
                st = max(0.05, float(strength or 0.5))
                _add_edge(u, v, 1.8 * st)
                _add_edge(v, u, 1.4 * st)

        # 4. `artist_links` (artist <-> similar_artist)
        if table_exists(db, "artist_links"):
            try:
                for sa, ca, strength in db.execute(
                    "select seed_artist, cand_artist, strength from artist_links"
                ):
                    nsa, nca = _norm(sa), _norm(ca)
                    if not nsa or not nca or nsa == nca:
                        continue
                    u = node_map.get(("a", nsa))
                    v = node_map.get(("a", nca))
                    if u is not None and v is not None:
                        st = max(0.05, float(strength or 0.5))
                        _add_edge(u, v, 1.3 * st)
                        _add_edge(v, u, 1.0 * st)
            except sqlite3.Error:
                pass

        # 5. `track_tags` + inline genres (TF-IDF)
        track_tag_rows: list[tuple[int, str, float]] = []
        if table_exists(db, "track_tags"):
            try:
                for tid, tag, weight in db.execute("select tid, tag, weight from track_tags"):
                    nt = _norm(tag)
                    if nt and tid in self._tid_to_node:
                        track_tag_rows.append((tid, nt, max(0.05, float(weight or 0.5))))
                        tag_df[nt] += 1
            except sqlite3.Error:
                pass

        for tid, nt, weight in track_tag_rows:
            df = tag_df.get(nt, 1)
            if df < 2:
                continue
            idf = math.log((total_tracks + 1.0) / (df + 1.0)) + 0.4
            w = 0.75 * weight * min(3.0, idf) / math.sqrt(df)
            t_node = self._tid_to_node[tid]
            g_node = _node(("g", nt))
            _add_edge(t_node, g_node, w)
            _add_edge(g_node, t_node, w)

        for tid, gs in track_genres.items():
            t_node = self._tid_to_node[tid]
            for g in gs:
                df = tag_df.get(g, 1)
                if df < 2:
                    continue
                idf = math.log((total_tracks + 1.0) / (df + 1.0)) + 0.4
                w = 0.55 * min(3.0, idf) / math.sqrt(df)
                g_node = _node(("g", g))
                _add_edge(t_node, g_node, w)
                _add_edge(g_node, t_node, w)

        # Row-normalize into compact adjacency lists
        self._adj = []
        for nbrs in raw_edges:
            if not nbrs:
                self._adj.append([])
                continue
            s = sum(nbrs.values())
            if s <= 0:
                self._adj.append([])
                continue
            inv = 1.0 / s
            self._adj.append([(v, w * inv) for v, w in nbrs.items()])

    def score(self, seedset: set[int] | dict[int, float]) -> dict[int, float]:
        """Run Personalized PageRank from `seedset`; returns `{tid: score in (0, 1]}`."""
        if not seedset or not self._adj:
            return {}

        restart: dict[int, float] = {}
        if isinstance(seedset, dict):
            total_w = 0.0
            for tid, w in seedset.items():
                node = self._tid_to_node.get(tid)
                if node is not None and w > 0:
                    restart[node] = restart.get(node, 0.0) + float(w)
                    total_w += float(w)
            if total_w <= 0:
                return {}
            inv = 1.0 / total_w
            restart = {u: w * inv for u, w in restart.items()}
        else:
            nodes = [self._tid_to_node[tid] for tid in seedset if tid in self._tid_to_node]
            if not nodes:
                return {}
            inv = 1.0 / len(nodes)
            restart = {u: inv for u in nodes}

        alpha = self.alpha
        one_minus = 1.0 - alpha
        adj = self._adj
        p: dict[int, float] = dict(restart)

        for _ in range(self.iterations):
            nxt: dict[int, float] = {u: alpha * w for u, w in restart.items()}
            for u, mass in p.items():
                if mass < 1e-7:
                    continue
                edges = adj[u]
                if not edges:
                    continue
                push = one_minus * mass
                for v, prob in edges:
                    nxt[v] = nxt.get(v, 0.0) + push * prob
            p = nxt

        # Extract track scores and calibrate smoothly to (0, 1] using log scaling
        # anchored on non-seed tracks so seeds don't squash all recommendations near 0.
        seed_nodes = set(restart)
        raw_track: dict[int, float] = {}
        non_seed_vals: list[float] = []
        for u, mass in p.items():
            tid = self._node_to_tid.get(u)
            if tid is not None and mass > 1e-8:
                raw_track[tid] = mass
                if u not in seed_nodes:
                    non_seed_vals.append(mass)

        if not raw_track:
            return {}

        if non_seed_vals:
            ref = max(non_seed_vals)
        else:
            ref = max(raw_track.values())
        if ref <= 1e-12:
            return {}

        scale = 24.0 / ref
        denom = math.log1p(24.0)
        return {tid: min(1.0, math.log1p(val * scale) / denom) for tid, val in raw_track.items()}


# ---------------------------------------------------------------------------
# 7. Contextual Bandit (Bayesian Linear Thompson Sampling, Sherman-Morrison)
# ---------------------------------------------------------------------------


def _time_context(now: float | None = None) -> tuple[float, float, float]:
    dt = datetime.fromtimestamp(now if now is not None else time.time())
    hour = dt.hour + dt.minute / 60.0
    ang = 2.0 * math.pi * hour / 24.0
    weekend = 0.5 if dt.weekday() >= 5 else -0.5
    return math.sin(ang) * 0.5, math.cos(ang) * 0.5, weekend


def _cholesky(mat: list[list[float]]) -> list[list[float]]:
    """Lower-triangular Cholesky decomposition L of SPD matrix `mat` (pure Python)."""
    n = len(mat)
    L = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1):
            s = sum(L[i][k] * L[j][k] for k in range(j))
            if i == j:
                diag = mat[i][i] - s
                L[i][j] = math.sqrt(max(1e-6, diag))
            else:
                L[i][j] = (mat[i][j] - s) / L[j][j]
    return L


class ContextualBandit:
    """Gaussian Linear Thompson Sampling bandit persisted in `bandit_state`.

    - Explicit missingness: missing features are centered at 0.0 (neutral).
    - Adds time-of-day context (`sin/cos` hour, weekend).
    - Updates posterior `(mu, Sigma)` via exact Sherman-Morrison rank-1 update.
    - Samples `theta ~ N(mu, (beta^2) * Sigma)` via Cholesky decomposition.
    """

    PRIOR_MU = [
        0.70,  # sound
        0.80,  # taste
        0.60,  # lists
        0.55,  # related
        0.70,  # session
        0.55,  # mood
        0.50,  # social
        0.65,  # graph (PPR)
        0.55,  # cluster (multi-interest)
        0.00,  # intercept
        0.00,  # sin(hour)
        0.00,  # cos(hour)
        0.00,  # weekend
    ]

    def __init__(
        self,
        mu: list[float] | None = None,
        sigma: list[list[float]] | None = None,
        updates: int = 0,
        noise_var: float = 0.25,
    ):
        self.dim = BANDIT_DIM
        self.noise_var = float(noise_var)
        self.updates = int(updates)
        if mu is not None and len(mu) == self.dim:
            self.mu = [float(x) for x in mu]
        else:
            self.mu = list(self.PRIOR_MU)
        if sigma is not None and len(sigma) == self.dim and all(len(r) == self.dim for r in sigma):
            self.sigma = [[float(x) for x in r] for r in sigma]
        else:
            # Diagonal Gaussian prior covariance
            self.sigma = [
                [0.25 if i == j else 0.0 for j in range(self.dim)] for i in range(self.dim)
            ]

    @classmethod
    def load(cls, db: sqlite3.Connection) -> ContextualBandit:
        if not table_exists(db, "bandit_state"):
            return cls()
        try:
            row = db.execute("select value from bandit_state where k='posterior'").fetchone()
        except sqlite3.Error:
            return cls()
        if not row:
            return cls()
        try:
            data = json.loads(row[0])
            return cls(
                mu=data.get("mu"),
                sigma=data.get("sigma"),
                updates=int(data.get("updates", 0)),
                noise_var=float(data.get("noise_var", 0.25)),
            )
        except (ValueError, TypeError, KeyError):
            return cls()

    def save(self, db: sqlite3.Connection, *, now: float | None = None) -> None:
        if not _ensure_local_table(db, "bandit_state"):
            return
        payload = json.dumps(
            {
                "mu": [round(x, 6) for x in self.mu],
                "sigma": [[round(x, 6) for x in r] for r in self.sigma],
                "updates": self.updates,
                "noise_var": self.noise_var,
            }
        )
        ts = now if now is not None else time.time()
        try:
            db.execute(
                "insert or replace into bandit_state(k, value, updated) values('posterior', ?, ?)",
                (payload, ts),
            )
        except sqlite3.Error:
            pass

    @staticmethod
    def featurize(features: dict[str, float], *, now: float | None = None) -> list[float]:
        """Fixed-dimension vector with neutral 0.0 for missing signals + time-of-day context."""
        x = [
            (float(features[k]) - 0.5) if (k in features and features[k] is not None) else 0.0
            for k in BANDIT_SIGNALS
        ]
        sh, ch, wk = _time_context(now)
        x.extend((0.25, sh, ch, wk))
        return x

    def update(self, features: dict[str, float], reward: float, *, now: float | None = None) -> dict[str, Any]:
        """Sherman-Morrison rank-1 Bayesian Gaussian posterior update."""
        x = self.featurize(features, now=now)
        y = _clamp(reward) - 0.5

        # s_x = Sigma @ x
        s_x = [math.sumprod(row, x) for row in self.sigma]
        denom = self.noise_var + math.sumprod(x, s_x)
        if denom <= 1e-12:
            return self.summary()

        pred = math.sumprod(self.mu, x)
        err = y - pred
        inv_denom = 1.0 / denom

        # Mean update: mu <- mu + (s_x / denom) * (y - mu^T x)
        for i in range(self.dim):
            self.mu[i] = max(-2.5, min(2.5, self.mu[i] + s_x[i] * inv_denom * err))

        # Covariance update (Sherman-Morrison): Sigma <- Sigma - (s_x s_x^T) / denom
        for i in range(self.dim):
            si = s_x[i] * inv_denom
            row_i = self.sigma[i]
            for j in range(i, self.dim):
                val = row_i[j] - si * s_x[j]
                row_i[j] = val
                self.sigma[j][i] = val
            if row_i[i] < 1e-4:
                row_i[i] = 1e-4

        self.updates += 1
        return self.summary()

    def sample_theta(self, beta: float = 0.25, rng: random.Random | None = None) -> list[float]:
        """Sample parameter vector from N(mu, (beta^2) * Sigma) via Cholesky."""
        b = max(0.0, float(beta))
        if b <= 1e-9:
            return list(self.mu)
        L = _cholesky(self.sigma)
        g = rng.gauss if rng is not None else random.gauss
        z = [g(0.0, 1.0) for _ in range(self.dim)]
        return [self.mu[i] + b * math.sumprod(L[i], z) for i in range(self.dim)]

    def score_with_theta(
        self, theta: list[float], features: dict[str, float], *, now: float | None = None
    ) -> float:
        x = self.featurize(features, now=now)
        raw = math.sumprod(theta, x)
        # Smoothly map linear prediction into (0, 1)
        return 1.0 / (1.0 + math.exp(-max(-12.0, min(12.0, 2.2 * raw))))

    def score(
        self,
        features: dict[str, float],
        *,
        explore: float = 0.18,
        now: float | None = None,
        rng: random.Random | None = None,
    ) -> float:
        theta = self.sample_theta(beta=explore, rng=rng)
        return self.score_with_theta(theta, features, now=now)

    def summary(self) -> dict[str, Any]:
        weights = {
            k: round(_clamp(self.mu[idx], 0.0, 1.5), 5) for idx, k in enumerate(BANDIT_SIGNALS)
        }
        avg_std = sum(math.sqrt(max(0.0, self.sigma[i][i])) for i in range(len(BANDIT_SIGNALS))) / len(
            BANDIT_SIGNALS
        )
        return {
            "weights": weights,
            "updates": self.updates,
            "uncertainty": round(avg_std, 5),
        }


def update_bandit(
    db: sqlite3.Connection,
    features: dict[str, float],
    reward: float,
    *,
    now: float | None = None,
) -> dict[str, Any]:
    """Update `bandit_state` posterior from feedback and return updated weights summary."""
    bandit = ContextualBandit.load(db)
    summary = bandit.update(features, reward, now=now)
    bandit.save(db, now=now)
    return summary


# ---------------------------------------------------------------------------
# Multi-Interest Profile & MMR Diversification + Smooth Transitions
# ---------------------------------------------------------------------------


class MultiInterestProfile:
    """Represents a user's taste as K distinct interest clusters instead of truncating to 20 tracks."""

    def __init__(
        self,
        clusters: list[dict[str, Any]],
        anchor_ids: list[int],
    ):
        self.clusters = clusters
        self.anchor_ids = anchor_ids

    def score(
        self,
        artist_norm: str,
        meta: dict[str, Any],
        tags: dict[str, float] | None,
        playlists: set[int],
        emb: list[float] | None,
        emb_model: str,
    ) -> float:
        if not self.clusters:
            return 0.0

        cand_tags: dict[str, float] = {}
        if tags:
            cand_tags.update(tags)
        for g in _terms(meta.get("genre")):
            cand_tags.setdefault(g, 0.85)
        cand_tags_norm = _l2_normalize_sparse(cand_tags) if cand_tags else {}

        sims: list[float] = []
        for cl in self.clusters:
            parts: list[float] = []
            if artist_norm and artist_norm in cl["artists"]:
                parts.append(min(1.0, 0.65 + 0.35 * cl["artists"][artist_norm]))
            if playlists and cl["playlists"]:
                overlap = sum(cl["playlists"].get(p, 0.0) for p in playlists)
                if overlap > 0:
                    parts.append(min(1.0, overlap))
            if cand_tags_norm and cl["tags"]:
                tsim = _sparse_dot(cand_tags_norm, cl["tags"])
                if tsim > 0.05:
                    parts.append(min(1.0, tsim))
            if emb and cl["emb"] and emb_model == cl["emb_model"]:
                esim = _dense_cosine(emb, cl["emb"])
                if esim is not None and esim > 0.15:
                    parts.append(_clamp(esim))
            if parts:
                # Consensus across signals for this interest cluster
                parts.sort(reverse=True)
                score = parts[0] if len(parts) == 1 else (0.7 * parts[0] + 0.3 * sum(parts) / len(parts))
                sims.append(score * cl["weight"])

        if not sims:
            return 0.0
        sims.sort(reverse=True)
        if len(sims) == 1:
            return _clamp(sims[0])
        return _clamp(0.8 * sims[0] + 0.2 * sims[1])


def build_multi_interest(
    db: sqlite3.Connection,
    seedset: set[int],
    tracks_artist: dict[int, str],
    lists_by_track: dict[int, set[int]],
    pl_names: dict[int, str],
    pl_sizes: dict[int, int],
    tags_by_track: dict[int, dict[str, float]],
    emb_map: dict[int, dict[str, Any]],
    total_tracks: int,
    collection_ranked: list[tuple[Any, ...]],
    *,
    use_saved_clusters: bool = True,
) -> MultiInterestProfile:
    """Build up to 12 taste interest clusters from `seedset` + balanced multi-interest anchors."""
    if not seedset:
        return MultiInterestProfile([], [])

    # Partition seedset by saved `embeddings.cluster_id` if available and appropriate,
    # else by strongest themed playlist/artist.
    groups: defaultdict[Any, list[int]] = defaultdict(list)
    has_saved_clusters = False
    if use_saved_clusters:
        for tid in seedset:
            e = emb_map.get(tid)
            if e and e.get("cluster_id") is not None:
                groups[("c", e["cluster_id"])].append(tid)
                has_saved_clusters = True

    if not has_saved_clusters or len(groups) < 2:
        groups.clear()
        for tid in seedset:
            pls = [
                pid
                for pid in lists_by_track.get(tid, ())
                if not _is_generic_playlist(pl_names.get(pid, ""), pl_sizes.get(pid, 1), total_tracks)
            ]
            if pls:
                best_pl = min(pls, key=lambda p: pl_sizes.get(p, 99999))
                groups[("p", best_pl)].append(tid)
            else:
                groups[("a", tracks_artist.get(tid, ""))].append(tid)

    # Keep up to 12 largest interest groups
    sorted_groups = sorted(groups.items(), key=lambda kv: -len(kv[1]))[:12]
    max_gsize = max((len(m) for _, m in sorted_groups), default=1)

    # Fetch inline genres for seedset members
    seed_genres: dict[int, set[str]] = {}
    if seedset:
        tids_list = list(seedset)
        for chunk_start in range(0, len(tids_list), 500):
            chunk = tids_list[chunk_start : chunk_start + 500]
            ph = ",".join("?" * len(chunk))
            for tid, g in db.execute(
                f"select id, json_extract(meta, '$.genre') from tracks where id in ({ph})", tuple(chunk)
            ):
                if g:
                    seed_genres[tid] = _terms(g)

    clusters: list[dict[str, Any]] = []
    # Also select balanced anchors (up to 32 total across clusters, prioritizing liked/recent)
    rank_pos = {item[-1]: idx for idx, item in enumerate(collection_ranked)}
    anchors: list[int] = []
    per_cluster_anchors = max(2, min(4, 32 // max(1, len(sorted_groups))))

    for _gkey, members in sorted_groups:
        if not members:
            continue
        m_sorted = sorted(members, key=lambda t: rank_pos.get(t, 10**9))
        anchors.extend(m_sorted[:per_cluster_anchors])

        ar_cnt: Counter[str] = Counter(tracks_artist.get(t, "") for t in members if tracks_artist.get(t))
        max_ar = max(ar_cnt.values(), default=1)
        artists_w = {a: c / max_ar for a, c in ar_cnt.items()}

        pl_w: defaultdict[int, float] = defaultdict(float)
        for t in members:
            for pid in lists_by_track.get(t, ()):
                pw = _playlist_weight(pl_names.get(pid, ""), pl_sizes.get(pid, 1), total_tracks)
                pl_w[pid] += pw
        max_pw = max(pl_w.values(), default=1.0) or 1.0
        playlists_w = {p: min(1.0, v / max_pw) for p, v in pl_w.items()}

        tg_acc: defaultdict[str, float] = defaultdict(float)
        for t in members:
            for tg, w in tags_by_track.get(t, {}).items():
                tg_acc[tg] += w
            for g in seed_genres.get(t, ()):
                tg_acc[g] += 0.8
        tags_norm = _l2_normalize_sparse(tg_acc) if tg_acc else {}

        # Mean embedding if consistent model exists
        emb_models = Counter(
            emb_map[t]["model"] for t in members if t in emb_map and emb_map[t]["vec"]
        )
        emb_model = emb_models.most_common(1)[0][0] if emb_models else ""
        mean_emb: list[float] | None = None
        if emb_model:
            vecs = [
                emb_map[t]["vec"]
                for t in members
                if t in emb_map and emb_map[t]["model"] == emb_model and emb_map[t]["vec"]
            ]
            if vecs:
                d_len = len(vecs[0])
                avg = [sum(v[j] for v in vecs) / len(vecs) for j in range(d_len)]
                an = math.hypot(*avg)
                if an > 1e-12:
                    mean_emb = [x / an for x in avg]

        weight = 0.78 + 0.22 * math.sqrt(len(members) / max_gsize)
        clusters.append(
            {
                "artists": artists_w,
                "playlists": playlists_w,
                "tags": tags_norm,
                "emb": mean_emb,
                "emb_model": emb_model,
                "weight": weight,
            }
        )

    # Deduplicate anchors while keeping order, cap at 32
    seen_a: set[int] = set()
    unique_anchors: list[int] = []
    for tid in anchors:
        if tid not in seen_a:
            seen_a.add(tid)
            unique_anchors.append(tid)
        if len(unique_anchors) >= 32:
            break

    return MultiInterestProfile(clusters, unique_anchors)


def _pair_similarity(
    a_info: dict[str, Any],
    b_info: dict[str, Any],
) -> float:
    """Fast track-to-track redundancy estimate for MMR diversification."""
    if a_info["artist"] == b_info["artist"]:
        return 1.0
    sim = 0.0
    if a_info.get("album") and a_info["album"] == b_info.get("album"):
        sim = max(sim, 0.65)
    if a_info.get("cluster_id") is not None and a_info["cluster_id"] == b_info.get("cluster_id"):
        sim = max(sim, 0.35)
    ta = a_info.get("tags")
    tb = b_info.get("tags")
    if ta and tb:
        inter = len(ta & tb)
        if inter:
            sim = max(sim, 0.65 * inter / math.sqrt(len(ta) * len(tb)))
    return sim


def _transition_cost(prev_info: dict[str, Any] | None, cand_info: dict[str, Any]) -> float:
    """Smooth transition penalty based on |dEnergy|, |dBpm|, and |dValence|."""
    if not prev_info:
        return 0.0
    costs: list[float] = []
    pe, ce = prev_info.get("energy"), cand_info.get("energy")
    if pe is not None and ce is not None:
        costs.append(abs(pe - ce))
    pb, cb = prev_info.get("bpm"), cand_info.get("bpm")
    if pb is not None and cb is not None and pb > 0 and cb > 0:
        costs.append(min(1.0, abs(pb - cb) / 60.0))
    pv, cv = prev_info.get("valence"), cand_info.get("valence")
    if pv is not None and cv is not None:
        costs.append(0.5 * abs(pv - cv))
    return sum(costs) / len(costs) if costs else 0.0


def mmr_select(
    pools: dict[bool, list[tuple[float, int, dict[str, float], float]]],
    tracks: dict[int, tuple[str, Any]],
    track_attrs: dict[int, dict[str, Any]],
    tail: list[int],
    count: int,
    novelty: float,
    spacing: int,
    explore: float,
    weights: dict[str, float],
) -> tuple[list[dict[str, Any]], int]:
    """Greedy MMR diversification + smooth transitions over pre-sorted fresh/familiar pools."""
    result: list[dict[str, Any]] = []
    unique: set[Any] = set()
    history_artists = [tracks[i][0] for i in tail if i in tracks]
    recent_selected: list[dict[str, Any]] = [
        track_attrs[i] for i in tail[-4:] if i in track_attrs
    ]
    prev_info: dict[str, Any] | None = (
        track_attrs.get(tail[-1]) if (tail and tail[-1] in track_attrs) else None
    )

    # Keep MMR gentle when explore=0 so exact top-1 relevance is always preserved.
    lam_mmr = 0.08 + 0.14 * _clamp(explore)
    lam_trans = 0.07
    window = 24

    for pos in range(count):
        prefer = round((pos + 1) * novelty) > sum(x["fresh"] for x in result)
        chosen = None
        chosen_fresh = prefer
        blocked = set(history_artists[-spacing:]) if spacing else set()

        for fresh in (prefer, not prefer):
            pool = pools[fresh]
            if not pool:
                continue
            # Collect top eligible candidates within window
            eligible: list[tuple[int, tuple[float, int, dict[str, float], float]]] = []
            for idx, item in enumerate(pool):
                tid = item[1]
                if tracks[tid][0] not in blocked and tracks[tid][1] not in unique:
                    eligible.append((idx, item))
                    if len(eligible) >= window:
                        break
            if not eligible:
                continue

            # Position 0 with no tail: always pick strict highest-scoring candidate.
            if not recent_selected and prev_info is None:
                best_idx = eligible[0][0]
            else:
                best_idx = eligible[0][0]
                best_obj = -1e9
                for idx, (sc, tid, _f, _base) in eligible:
                    info = track_attrs.get(tid)
                    if info is None:
                        obj = sc
                    else:
                        red = max(
                            (_pair_similarity(info, prev) for prev in recent_selected[-4:]),
                            default=0.0,
                        )
                        trans = _transition_cost(prev_info, info)
                        obj = (1.0 - lam_mmr) * sc - lam_mmr * red - lam_trans * trans
                    if obj > best_obj + 1e-12:
                        best_obj = obj
                        best_idx = idx

            chosen = pool.pop(best_idx)
            chosen_fresh = fresh
            break

        if not chosen:
            break

        score, tid, f, base = chosen
        history_artists.append(tracks[tid][0])
        unique.add(tracks[tid][1])
        info = track_attrs.get(tid)
        if info is not None:
            recent_selected.append(info)
            prev_info = info
        result.append(
            dict(
                id=tid,
                fresh=chosen_fresh,
                score=round(score, 4),
                affinity=round(base, 4),
                features={k: round(v, 4) for k, v in f.items()},
                weights=weights,
            )
        )

    remaining = sum(len(p) for p in pools.values()) if len(result) < count else 0
    return result, remaining


# ---------------------------------------------------------------------------
# 8. Live Queue Rebalancing
# ---------------------------------------------------------------------------


def rebalance_queue(
    db: sqlite3.Connection,
    c: dict[str, Any],
    playable: bool,
    excluded: set[int] | list[int],
    tail: list[int],
    context: list[tuple[int, float]],
    current_queue: list[int] | list[dict[str, Any]],
    learned: dict[str, float],
    *,
    offset: int = 0,
    now: float | None = None,
    preset_vector: list[float] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, Any]]:
    """Preserve `current_queue[:offset]` and re-rank fresh candidates for the remaining
    tail (up to 30 total) using live session steering, MMR, and smooth transitions.

    Returns `(new_rows, stats, vibe_summary)`.
    """
    import engine  # lazy import avoids circular dependency

    now = now if now is not None else time.time()
    off = max(0, min(10, int(offset)))
    total_target = 30
    excluded_set = {int(x) for x in (excluded or ())}

    # Normalize current_queue items (accept list[int] or list[dict])
    locked_rows: list[dict[str, Any]] = []
    locked_ids: list[int] = []
    if off > 0 and current_queue:
        raw_prefix = list(current_queue)[:off]
        candidate_ids: list[int] = []
        raw_by_id: dict[int, dict[str, Any]] = {}
        for item in raw_prefix:
            if isinstance(item, dict) and "id" in item:
                tid = int(item["id"])
                candidate_ids.append(tid)
                raw_by_id[tid] = item
            else:
                candidate_ids.append(int(item))

        if candidate_ids:
            ph = ",".join("?" * len(candidate_ids))
            blocked_artists = {
                a for a, r in db.execute("select artist, rule from artists") if r == "block"
            }
            valid_map = {
                r[0]: (r[1], r[2], r[3], r[4], r[5])
                for r in db.execute(
                    f"select id, artist, disliked, reported, path, stream from tracks where id in ({ph})",
                    tuple(candidate_ids),
                )
            }
            for tid in candidate_ids:
                if tid in excluded_set or tid in locked_ids or tid not in valid_map:
                    continue
                artist, disliked, reported, path, stream = valid_map[tid]
                if disliked or reported or _norm(artist) in blocked_artists:
                    continue
                if playable and not (path or stream):
                    continue
                locked_ids.append(tid)
                prev = raw_by_id.get(tid)
                if prev and "features" in prev and "score" in prev:
                    locked_rows.append(dict(prev))
                else:
                    locked_rows.append(
                        dict(
                            id=tid,
                            fresh=False,
                            score=1.0,
                            affinity=1.0,
                            features={},
                            weights=dict(learned if c.get("auto", True) else c.get("weights", {})),
                        )
                    )

    need = max(0, total_target - len(locked_rows))
    vibe_summary = session_vibe_summary(db, context)

    fresh_rows: list[dict[str, Any]] = []
    stats: dict[str, Any] = {}
    if need > 0:
        rank_excluded = excluded_set | set(locked_ids)
        rank_tail = list(tail or []) + locked_ids
        fresh_rows, rank_stats = engine.rank(
            db,
            c,
            playable,
            rank_excluded,
            rank_tail,
            context,
            need,
            learned,
            now=now,
            preset_vector=preset_vector,
        )
        stats = dict(rank_stats)

    return locked_rows + fresh_rows, stats, vibe_summary


# ---------------------------------------------------------------------------
# 9. Canonical v2 Feature Ingestion & CLAP Vibe Presets
# ---------------------------------------------------------------------------


def _clean_float_list(raw: Any, *, max_len: int = 2048) -> list[float] | None:
    if not isinstance(raw, list) or not (0 < len(raw) <= max_len):
        return None
    out: list[float] = []
    for x in raw:
        if isinstance(x, bool) or not isinstance(x, (int, float)):
            return None
        fx = float(x)
        if not math.isfinite(fx):
            return None
        out.append(fx)
    return out


def _load_stored_clap_presets(db: sqlite3.Connection) -> tuple[str, dict[str, dict[str, Any]]]:
    """Read stored CLAP preset vectors from `settings` table under key `'clap_presets'`."""
    if not table_exists(db, "settings"):
        return "", {}
    try:
        row = db.execute("select value from settings where k='clap_presets'").fetchone()
    except sqlite3.Error:
        return "", {}
    if not row:
        return "", {}
    try:
        payload = json.loads(row[0] or "{}")
    except (ValueError, TypeError):
        return "", {}
    if not isinstance(payload, dict):
        return "", {}
    model = str(payload.get("model") or "")
    by_id: dict[str, dict[str, Any]] = {}
    for item in payload.get("presets", []):
        if isinstance(item, dict) and item.get("id"):
            pid = str(item["id"]).strip()
            if pid:
                by_id[pid] = item
    return model, by_id


def ingest_feature_record(db: sqlite3.Connection, data: dict[str, Any]) -> tuple[int | None, str]:
    """Ingest a single JSONL v2 feature record (track audio features or `clap_presets` header).

    - `type == "clap_presets"`: persists preset vectors in `settings['clap_presets']` -> `(None, "clap_presets")`.
    - Track record: locates by `tid` or upserts by `(artist, title)` with `origin='features'`
      without overwriting user likes/playlists/path; packs `vector` (float16) and `mood_vec` (7 floats)
      into `embeddings`; writes `map_x`/`map_y`/`cluster_id` (using `map_model` if provided so PCA
      preserves external UMAP coords); merges audio metadata into `tracks.meta`; inserts `tags` into
      `track_tags`; updates `enrich_state.audio_at`. Returns `(tid, "track")`.
    """
    if not isinstance(data, dict):
        raise ValueError("Запись признаков должна быть JSON-объектом")

    now = time.time()

    # 1. CLAP presets header line
    if data.get("type") == "clap_presets":
        raw_presets = data.get("presets")
        if not isinstance(raw_presets, list):
            raise ValueError("Поле presets должно быть списком")
        model = str(data.get("model") or "")[:200]
        prev_model, prev_by_id = _load_stored_clap_presets(db)
        merged = dict(prev_by_id)
        for item in raw_presets:
            if not isinstance(item, dict):
                continue
            pid = str(item.get("id") or "").strip()[:80]
            if not pid:
                continue
            vec = _clean_float_list(item.get("vector"), max_len=2048)
            entry = dict(merged.get(pid, {}))
            entry["id"] = pid
            if item.get("name"):
                entry["name"] = str(item["name"]).strip()[:120]
            if item.get("prompt"):
                entry["prompt"] = str(item["prompt"]).strip()[:400]
            if vec is not None:
                entry["vector"] = [round(x, 6) for x in vec]
            merged[pid] = entry
        payload = {
            "model": model or prev_model,
            "presets": list(merged.values()),
            "updated": now,
        }
        db.execute(
            "insert or replace into settings(k, value) values('clap_presets', ?)",
            (json.dumps(payload, ensure_ascii=False),),
        )
        return None, "clap_presets"

    # 2. Locate or upsert track by `tid` or `(artist, title)`
    tid: int | None = None
    existing_meta_raw = "{}"
    raw_tid = data.get("tid")
    if isinstance(raw_tid, int) and not isinstance(raw_tid, bool) and raw_tid > 0:
        row = db.execute("select id, meta from tracks where id=?", (raw_tid,)).fetchone()
        if row is not None:
            tid = int(row[0])
            existing_meta_raw = row[1] or "{}"

    if tid is None:
        artist = str(data.get("artist") or "").strip()[:300]
        title = str(data.get("title") or "").strip()[:300]
        if not artist or not title:
            raise ValueError("Нужны artist и title или существующий tid")
        key = _norm(artist) + "\n" + _norm(title)
        row = db.execute("select id, meta from tracks where key=?", (key,)).fetchone()
        if row is not None:
            tid = int(row[0])
            existing_meta_raw = row[1] or "{}"
        else:
            cur = db.execute(
                "insert into tracks(artist, title, key, meta, origin) values(?,?,?,?,?)",
                (artist, title, key, "{}", "features"),
            )
            tid = int(cur.lastrowid)
            existing_meta_raw = "{}"

    # 3. Merge `tracks.meta` cleanly without stripping existing fields (`mbid`, `album`, `duration`, etc.)
    try:
        meta = json.loads(existing_meta_raw or "{}")
        if not isinstance(meta, dict):
            meta = {}
    except (ValueError, TypeError):
        meta = {}

    for k in ("genre", "language", "vocals", "album", "model", "mbid", "aiReason", "cohort"):
        val = data.get(k)
        if val not in (None, ""):
            meta[k] = str(val).strip()[:300]
    if data.get("youtube") and re.fullmatch(r"[a-zA-Z0-9_-]{11}", str(data["youtube"])):
        meta["youtube"] = str(data["youtube"])
    for k in ("energy", "valence", "popularity", "ai"):
        val = data.get(k)
        if val not in (None, "") and not isinstance(val, bool):
            fval = float(val)
            if math.isfinite(fval):
                meta[k] = round(_clamp(fval), 4)
    for k in ("year", "duration", "bpm"):
        val = data.get(k)
        if val not in (None, "") and not isinstance(val, bool):
            fval = float(val)
            if math.isfinite(fval) and fval > 0:
                meta[k] = int(round(fval))

    cf_vec = _clean_float_list(data.get("cf"), max_len=1024)
    if cf_vec is not None:
        meta["cf"] = cf_vec

    # Parse dense embedding vector & 7-axis mood_vec
    vec = _clean_float_list(data.get("vector"), max_len=2048)
    raw_mood = _clean_float_list(data.get("mood_vec"), max_len=16)
    mood_vec: list[float] | None = None
    if raw_mood is not None:
        if len(raw_mood) >= 7:
            mood_vec = [_clamp(x) for x in raw_mood[:7]]
            if "energy" not in meta:
                meta["energy"] = round(mood_vec[4], 4)
            if "valence" not in meta:
                meta["valence"] = round(mood_vec[5], 4)
        elif len(raw_mood) == 4:
            mood_vec = [_clamp(x) for x in raw_mood]

    # Store track metadata
    db.execute("update tracks set meta=? where id=?", (json.dumps(meta, ensure_ascii=False), tid))

    # 4. Upsert `embeddings` (packing float16 vec & mood_vec, preserving external UMAP map_model)
    raw_mx = data.get("map_x")
    raw_my = data.get("map_y")
    has_map = (
        isinstance(raw_mx, (int, float))
        and not isinstance(raw_mx, bool)
        and math.isfinite(raw_mx)
        and isinstance(raw_my, (int, float))
        and not isinstance(raw_my, bool)
        and math.isfinite(raw_my)
    )
    map_x = _clamp(float(raw_mx), -1.0, 1.0) if has_map else None
    map_y = _clamp(float(raw_my), -1.0, 1.0) if has_map else None

    raw_cid = data.get("cluster_id")
    cluster_id = int(raw_cid) if isinstance(raw_cid, int) and not isinstance(raw_cid, bool) else None

    map_model = str(data.get("map_model") or "").strip()[:120]
    rec_model = str(data.get("model") or "").strip()[:120]

    if vec is not None or mood_vec is not None or has_map or cluster_id is not None:
        if _ensure_local_table(db, "embeddings"):
            prev = db.execute(
                "select model, dim, vec, mood_vec, map_x, map_y, cluster_id from embeddings where tid=?",
                (tid,),
            ).fetchone()
            prev_model = prev[0] if prev else ""
            prev_dim = int(prev[1] or 0) if prev else 0
            prev_vec = prev[2] if prev else None
            prev_mood = prev[3] if prev else None
            prev_mx = prev[4] if prev else None
            prev_my = prev[5] if prev else None
            prev_cid = prev[6] if prev else None

            if map_model:
                final_model = map_model
            elif rec_model:
                if prev_model.lower().startswith("umap:") and not has_map:
                    final_model = f"umap:{_base_model(rec_model)}"
                else:
                    final_model = rec_model
            else:
                final_model = prev_model or "audio"

            final_vec = pack_f16(vec) if vec is not None else prev_vec
            final_dim = len(vec) if vec is not None else prev_dim
            final_mood = pack_f16(mood_vec) if mood_vec is not None else prev_mood
            final_mx = map_x if has_map else prev_mx
            final_my = map_y if has_map else prev_my
            final_cid = cluster_id if cluster_id is not None else prev_cid

            db.execute(
                """insert or replace into embeddings
                   (tid, model, dim, vec, mood_vec, map_x, map_y, cluster_id, updated)
                   values(?,?,?,?,?,?,?,?,?)""",
                (tid, final_model, final_dim, final_vec, final_mood, final_mx, final_my, final_cid, now),
            )

    # 5. Insert `tags` into `track_tags`
    raw_tags = data.get("tags")
    if isinstance(raw_tags, list) and raw_tags and _ensure_local_table(db, "track_tags"):
        source = (rec_model or "audio")[:60]
        tag_rows: list[tuple[int, str, float, str]] = []
        for item in raw_tags[:50]:
            if isinstance(item, dict):
                t_name = _norm(item.get("tag"))
                t_w = item.get("weight", 0.8)
                w = _clamp(float(t_w)) if isinstance(t_w, (int, float)) and not isinstance(t_w, bool) else 0.8
            elif isinstance(item, str):
                t_name = _norm(item)
                w = 0.8
            else:
                continue
            if t_name and w > 0:
                tag_rows.append((tid, t_name[:80], round(w, 4), source))
        if tag_rows:
            db.executemany(
                "insert or replace into track_tags(tid, tag, weight, source) values(?,?,?,?)",
                tag_rows,
            )

    # 6. Mark `enrich_state.audio_at = now`
    if _ensure_local_table(db, "enrich_state"):
        db.execute(
            """insert into enrich_state(tid, audio_at) values(?, ?)
               on conflict(tid) do update set audio_at=excluded.audio_at""",
            (tid, now),
        )

    return tid, "track"


def get_clap_presets(db: sqlite3.Connection) -> list[dict[str, Any]]:
    """Return curated CLAP vibe presets merged with stored vectors' presence (no raw vectors)."""
    stored_model, stored_by_id = _load_stored_clap_presets(db)
    seen: set[str] = set()
    out: list[dict[str, Any]] = []

    for preset in DEFAULT_CLAP_PRESETS:
        pid = preset["id"]
        seen.add(pid)
        stored = stored_by_id.get(pid)
        has_vec = bool(stored and isinstance(stored.get("vector"), list) and stored["vector"])
        out.append(
            {
                "id": pid,
                "name": str((stored or {}).get("name") or preset["name"]),
                "prompt": str((stored or {}).get("prompt") or preset["prompt"]),
                "has_vector": has_vec,
                "model": stored_model if has_vec else "",
            }
        )

    for pid, stored in stored_by_id.items():
        if pid in seen:
            continue
        has_vec = bool(isinstance(stored.get("vector"), list) and stored["vector"])
        out.append(
            {
                "id": pid,
                "name": str(stored.get("name") or pid),
                "prompt": str(stored.get("prompt") or ""),
                "has_vector": has_vec,
                "model": stored_model if has_vec else "",
            }
        )
    return out


def score_preset_match(
    db: sqlite3.Connection,
    preset_id_or_vec: str | list[float] | dict[str, Any],
    track_embeddings: dict[int, dict[str, Any]] | None = None,
    track_moods: dict[int, dict[str, float]] | None = None,
    track_meta: dict[int, dict[str, Any]] | None = None,
    track_tags: dict[int, dict[str, float]] | None = None,
) -> dict[int, float]:
    """Score tracks against a CLAP vibe preset ID or custom free-text CLAP vector.

    - Uses fast pure-Python cosine similarity (`math.sumprod`) when both preset and track
      have compatible CLAP vectors.
    - Gracefully falls back to `mood_target` matching (7-axis `mood_vec` / `meta.energy` /
      `meta.valence`) + tag overlap so presets work even before the GPU worker runs.
    """
    preset_vec: list[float] | None = None
    preset_model = ""
    mood_target: dict[str, float] = {}
    preset_tags: set[str] = set()

    if isinstance(preset_id_or_vec, (list, tuple)):
        preset_vec = _clean_float_list(list(preset_id_or_vec), max_len=2048)
    elif isinstance(preset_id_or_vec, dict):
        preset_vec = _clean_float_list(preset_id_or_vec.get("vector"), max_len=2048)
        preset_model = str(preset_id_or_vec.get("model") or "")
        pid = str(preset_id_or_vec.get("id") or "").strip()
        for p in DEFAULT_CLAP_PRESETS:
            if p["id"] == pid:
                mood_target = dict(p["mood_target"])
                preset_tags = set(p["tags"])
                break
    elif isinstance(preset_id_or_vec, str):
        pid = preset_id_or_vec.strip()
        stored_model, stored_by_id = _load_stored_clap_presets(db)
        stored = stored_by_id.get(pid)
        if stored:
            preset_vec = _clean_float_list(stored.get("vector"), max_len=2048)
            preset_model = stored_model
        for p in DEFAULT_CLAP_PRESETS:
            if p["id"] == pid:
                mood_target = dict(p["mood_target"])
                preset_tags = set(p["tags"])
                break

    if not preset_vec and not mood_target and not preset_tags:
        return {}

    if track_embeddings is None:
        track_embeddings = load_embeddings_map(db)
    if track_tags is None:
        track_tags = load_tags_map(db)
    if track_meta is None:
        track_meta = {}
        for tid, raw in db.execute("select id, meta from tracks"):
            try:
                track_meta[tid] = json.loads(raw or "{}")
            except (ValueError, TypeError):
                track_meta[tid] = {}

    preset_norm = math.hypot(*preset_vec) if preset_vec else 0.0
    preset_dim = len(preset_vec) if preset_vec else 0
    candidate_tids = set(track_meta) | set(track_embeddings) | set(track_tags)
    if track_moods:
        candidate_tids |= set(track_moods)

    scores: dict[int, float] = {}
    for tid in candidate_tids:
        e_info = track_embeddings.get(tid)
        meta = track_meta.get(tid) or {}
        tags = track_tags.get(tid)

        # 1. CLAP vector cosine similarity (when dimensions & model space match)
        vec_score: float | None = None
        if preset_vec and preset_norm > 1e-12:
            t_vec: list[float] | None = None
            t_model = ""
            if e_info and e_info.get("vec") and len(e_info["vec"]) == preset_dim:
                t_vec = e_info["vec"]
                t_model = e_info.get("model", "")
            elif isinstance(meta.get("vector"), list) and len(meta["vector"]) == preset_dim:
                t_vec = meta["vector"]
                t_model = str(meta.get("model") or "")
            if t_vec is not None and _compatible_emb_model(t_model, preset_model):
                tn = math.hypot(*t_vec)
                if tn > 1e-12:
                    cos = max(-1.0, min(1.0, math.sumprod(t_vec, preset_vec) / (tn * preset_norm)))
                    vec_score = _clamp(0.5 + 0.5 * cos)

        # 2. Fallback / auxiliary 7-axis mood_target + tag match
        mood_score: float | None = None
        if mood_target:
            if track_moods is not None and tid in track_moods:
                tm = track_moods[tid]
            else:
                m_vec = e_info["mood_vec"] if e_info else None
                tm = _extract_mood(meta, tags, m_vec)
            if tm:
                diffs = [1.0 - abs(tm[ax] - tgt) for ax, tgt in mood_target.items() if ax in tm]
                if diffs:
                    mood_score = _clamp(sum(diffs) / len(diffs))

        tag_score: float | None = None
        if preset_tags:
            all_t: dict[str, float] = dict(tags) if tags else {}
            for g in _terms(meta.get("genre")):
                all_t.setdefault(g, 0.8)
            if all_t:
                matched = sum(
                    w
                    for t, w in all_t.items()
                    if t in preset_tags or any(pt in t for pt in preset_tags if len(pt) >= 4)
                )
                if matched > 0:
                    tag_score = _clamp(0.55 + 0.45 * min(1.0, matched / 1.4))

        # Combine available signals
        if vec_score is not None:
            if mood_score is not None:
                scores[tid] = round(_clamp(0.75 * vec_score + 0.25 * mood_score), 4)
            else:
                scores[tid] = round(vec_score, 4)
        elif mood_score is not None and tag_score is not None:
            scores[tid] = round(_clamp(0.65 * mood_score + 0.35 * tag_score), 4)
        elif mood_score is not None:
            scores[tid] = round(mood_score, 4)
        elif tag_score is not None:
            scores[tid] = round(tag_score, 4)

    return scores


# ---------------------------------------------------------------------------
# 10. Interactive Wave Recommendation Map (`get_wave_map`, 1400x680 canonical)
# ---------------------------------------------------------------------------

_MAP_X_MIN = 80.0
_MAP_X_MAX = 1320.0
_MAP_Y_MIN = 70.0
_MAP_Y_MAX = 610.0
_MAP_MIN_DIST = 112.0  # Guarantees >= 108px center-to-center separation for equal-diameter covers


def _clamp_board(x: float, y: float) -> tuple[float, float]:
    return (
        max(_MAP_X_MIN, min(_MAP_X_MAX, float(x))),
        max(_MAP_Y_MIN, min(_MAP_Y_MAX, float(y))),
    )


def _mood_region_label(moods: list[dict[str, float]], fallback: str) -> str:
    if not moods:
        return fallback
    sums: defaultdict[str, float] = defaultdict(float)
    cnts: Counter[str] = Counter()
    for m in moods:
        for k, v in m.items():
            sums[k] += v
            cnts[k] += 1
    avg = {k: sums[k] / cnts[k] for k in cnts if cnts[k] > 0}
    if avg.get("aggressive", 0.0) >= 0.62:
        return "Тяжёлое и драйв"
    if avg.get("sad", 0.0) >= 0.62:
        return "Меланхолия"
    if avg.get("relaxed", 0.0) >= 0.62:
        return "Спокойное"
    if avg.get("happy", 0.0) >= 0.62 or avg.get("valence", 0.5) >= 0.68:
        return "Светлое и поп"
    if avg.get("energy", 0.5) >= 0.68:
        return "Энергия"
    if avg.get("energy", 0.5) <= 0.35:
        return "Атмосфера"
    return fallback


def _wave_map_node_similarity(
    a_feat: dict[str, float],
    b_feat: dict[str, float],
    a_cid: int | None,
    b_cid: int | None,
    a_vec: list[float] | None,
    b_vec: list[float] | None,
    a_model: str,
    b_model: str,
) -> float:
    sim = 0.0
    if a_cid is not None and a_cid == b_cid:
        sim = max(sim, 0.60)
    if a_feat and b_feat:
        sim = max(sim, _sparse_dot(a_feat, b_feat))
    if a_vec and b_vec and len(a_vec) == len(b_vec) and _compatible_emb_model(a_model, b_model):
        c = _dense_cosine(a_vec, b_vec)
        if c is not None and c > 0.25:
            sim = max(sim, c)
    return _clamp(sim)


def _relax_wave_map_positions(
    xs: list[float],
    ys: list[float],
    fixed_mask: list[bool],
    sim_pairs: list[tuple[int, int, float]],
    *,
    min_dist: float = 114.0,
    iters: int = 44,
) -> None:
    """Deterministic collision-free force relaxation in [80, 1320] x [70, 610].
    Fixed (pinned) nodes NEVER move; free nodes separate cleanly to >= 108px.
    """
    n = len(xs)
    if n <= 1:
        return

    # Scale target separation slightly only if board is abnormally overcrowded (>48 nodes)
    eff_min = min_dist if n <= 48 else max(86.0, min_dist * math.sqrt(48.0 / n))
    min_d2 = eff_min * eff_min

    # Soft inner margin keeps clusters from jamming against the hard board edges
    soft_x_min, soft_x_max = _MAP_X_MIN + 24.0, _MAP_X_MAX - 24.0
    soft_y_min, soft_y_max = _MAP_Y_MIN + 20.0, _MAP_Y_MAX - 20.0

    for it in range(iters):
        dx = [0.0] * n
        dy = [0.0] * n
        max_overlap = 0.0

        # Repulsion between overlapping pairs
        for i in range(n):
            xi, yi, fi = xs[i], ys[i], fixed_mask[i]
            for j in range(i + 1, n):
                fj = fixed_mask[j]
                if fi and fj:
                    continue
                vx = xs[j] - xi
                vy = ys[j] - yi
                d2 = vx * vx + vy * vy
                if d2 < min_d2:
                    if d2 < 1e-6:
                        ang = (i * 1.6180339 + j * 2.3999632 + it * 0.13) % (2.0 * math.pi)
                        ux, uy = math.cos(ang), math.sin(ang)
                        d = 0.0
                    else:
                        d = math.sqrt(d2)
                        ux, uy = vx / d, vy / d
                    ov = eff_min - d
                    if ov > max_overlap:
                        max_overlap = ov
                    if fi:
                        push = 1.08 * ov
                        dx[j] += ux * push
                        dy[j] += uy * push
                    elif fj:
                        push = 1.08 * ov
                        dx[i] -= ux * push
                        dy[i] -= uy * push
                    else:
                        push = 0.56 * ov
                        dx[i] -= ux * push
                        dy[i] -= uy * push
                        dx[j] += ux * push
                        dy[j] += uy * push

        # Gentle semantic attraction in early iterations so similar tracks stay grouped
        if it < 16 and sim_pairs:
            for i, j, s in sim_pairs:
                fi, fj = fixed_mask[i], fixed_mask[j]
                if fi and fj:
                    continue
                vx = xs[j] - xs[i]
                vy = ys[j] - ys[i]
                d = math.hypot(vx, vy)
                if d > 220.0:
                    pull = min(5.0, 0.012 * s * (d - 190.0))
                    ux, uy = vx / d, vy / d
                    if fi:
                        dx[j] -= ux * pull
                        dy[j] -= uy * pull
                    elif fj:
                        dx[i] += ux * pull
                        dy[i] += uy * pull
                    else:
                        dx[i] += ux * pull * 0.5
                        dy[i] += uy * pull * 0.5
                        dx[j] -= ux * pull * 0.5
                        dy[j] -= uy * pull * 0.5

        # Apply clamped displacements + soft wall cushion to free nodes only
        for i in range(n):
            if fixed_mask[i]:
                continue
            if xs[i] < soft_x_min:
                dx[i] += 0.35 * (soft_x_min - xs[i])
            elif xs[i] > soft_x_max:
                dx[i] -= 0.35 * (xs[i] - soft_x_max)
            if ys[i] < soft_y_min:
                dy[i] += 0.35 * (soft_y_min - ys[i])
            elif ys[i] > soft_y_max:
                dy[i] -= 0.35 * (ys[i] - soft_y_max)

            step = math.hypot(dx[i], dy[i])
            if step > 52.0:
                scale = 52.0 / step
                dx[i] *= scale
                dy[i] *= scale
            nx, ny = _clamp_board(xs[i] + dx[i], ys[i] + dy[i])
            xs[i], ys[i] = nx, ny

        if it >= 18 and max_overlap < 0.25:
            break

    # Deterministic spiral-slot cleanup for any free node still pinched < 109px
    hard_min = min(109.5, eff_min)
    for i in range(n):
        if fixed_mask[i]:
            continue
        cur_min = min((math.hypot(xs[i] - xs[j], ys[i] - ys[j]) for j in range(n) if j != i), default=999.0)
        if cur_min >= hard_min:
            continue
        orig_x, orig_y = xs[i], ys[i]
        best_x, best_y = orig_x, orig_y
        best_d = cur_min
        found = False
        for rad in (45.0, 90.0, 140.0, 200.0, 270.0, 360.0, 480.0, 620.0):
            for k in range(18):
                ang = (2.0 * math.pi * k / 18.0) + (i * 0.37)
                cx, cy = _clamp_board(orig_x + rad * math.cos(ang), orig_y + rad * math.sin(ang))
                md = min((math.hypot(cx - xs[j], cy - ys[j]) for j in range(n) if j != i), default=999.0)
                if md >= hard_min:
                    best_x, best_y = cx, cy
                    found = True
                    break
                if md > best_d:
                    best_d = md
                    best_x, best_y = cx, cy
            if found:
                break
        xs[i], ys[i] = best_x, best_y


def _build_wave_regions(
    node_records: list[dict[str, Any]],
    xs: list[float],
    ys: list[float],
    cluster_names: dict[int, str],
    tags_by_tid: dict[int, dict[str, float]],
    meta_by_tid: dict[int, dict[str, Any]],
    mood_by_tid: dict[int, dict[str, float]],
    artist_by_tid: dict[int, str],
) -> tuple[list[dict[str, Any]], list[str]]:
    """Compute 4-7 crisp region labels positioned in open gaps near cluster centroids."""
    n = len(node_records)
    if n == 0:
        return [], []

    # Group visible nodes by cluster_id when >= 2 clusters exist; otherwise spatial k-means on (x, y)
    groups: defaultdict[Any, list[int]] = defaultdict(list)
    for idx, rec in enumerate(node_records):
        cid = rec["cluster_id"]
        if cid is not None:
            groups[cid].append(idx)

    use_clusters = len(groups) >= 2
    if not use_clusters:
        groups.clear()
        k = min(max(1, n // 5) if n >= 10 else max(1, min(4, n)), 6)
        if n >= 16:
            k = max(4, min(6, k))
        # Deterministic spatial k-means on normalized (x, y)
        order = sorted(range(n), key=lambda i: (xs[i], ys[i]))
        step = max(1, n // k)
        centers = [(xs[order[min(n - 1, j * step)]], ys[order[min(n - 1, j * step)]]) for j in range(k)]
        assign = [0] * n
        for _ in range(8):
            for i in range(n):
                assign[i] = min(
                    range(k),
                    key=lambda c_idx: (xs[i] - centers[c_idx][0]) ** 2 + (ys[i] - centers[c_idx][1]) ** 2,
                )
            for c_idx in range(k):
                mem = [i for i in range(n) if assign[i] == c_idx]
                if mem:
                    centers[c_idx] = (
                        sum(xs[i] for i in mem) / len(mem),
                        sum(ys[i] for i in mem) / len(mem),
                    )
        for i, c_idx in enumerate(assign):
            groups[None if k == 1 else f"sp:{c_idx}"].append(i)

    # Sort groups by size desc; merge extra groups past 7 into nearest spatial group
    sorted_groups = sorted(groups.items(), key=lambda kv: (-len(kv[1]), str(kv[0])))
    if len(sorted_groups) > 7:
        kept = [[k, list(v)] for k, v in sorted_groups[:7]]
        kept_centers = [
            (sum(xs[i] for i in v) / len(v), sum(ys[i] for i in v) / len(v)) for _, v in kept
        ]
        for _gk, extra_idxs in sorted_groups[7:]:
            for idx in extra_idxs:
                best = min(
                    range(len(kept)),
                    key=lambda j: (xs[idx] - kept_centers[j][0]) ** 2 + (ys[idx] - kept_centers[j][1]) ** 2,
                )
                kept[best][1].append(idx)
        sorted_groups = [(k, v) for k, v in kept]

    # If we have < 4 regions on a rich map (>= 16 nodes), split the largest group spatially once
    while len(sorted_groups) < 4 and n >= 16:
        largest_idx = max(range(len(sorted_groups)), key=lambda j: len(sorted_groups[j][1]))
        gk, mem = sorted_groups[largest_idx]
        if len(mem) < 6:
            break
        # Split along wider spatial axis
        span_x = max(xs[i] for i in mem) - min(xs[i] for i in mem)
        span_y = max(ys[i] for i in mem) - min(ys[i] for i in mem)
        mem_sorted = sorted(mem, key=lambda i: xs[i] if span_x >= span_y else ys[i])
        mid = len(mem_sorted) // 2
        sorted_groups[largest_idx] = (gk, mem_sorted[:mid])
        sorted_groups.append((f"sub:{len(sorted_groups)}", mem_sorted[mid:]))

    regions: list[dict[str, Any]] = []
    node_regions = [""] * n
    used_names: set[str] = set()
    placed_xy: list[tuple[float, float]] = []

    for g_idx, (gkey, mem) in enumerate(sorted_groups, start=1):
        if not mem:
            continue
        cid = gkey if isinstance(gkey, int) else None
        # Pick clean label: cluster name -> top tag/genre -> mood descriptor -> top artist
        label = ""
        if cid is not None and cluster_names.get(cid):
            label = cluster_names[cid].strip()
        if not label:
            tag_cnt: Counter[str] = Counter()
            for idx in mem:
                tid = node_records[idx]["id"]
                for tg, w in tags_by_tid.get(tid, {}).items():
                    tag_cnt[tg] += w
                for g in _terms(meta_by_tid.get(tid, {}).get("genre")):
                    tag_cnt[g] += 0.8
            if tag_cnt:
                for tg, _ in tag_cnt.most_common(5):
                    cand = tg.title()
                    if _norm(cand) not in used_names:
                        label = cand
                        break
        if not label:
            mem_moods = [mood_by_tid[node_records[idx]["id"]] for idx in mem if node_records[idx]["id"] in mood_by_tid]
            cand = _mood_region_label(mem_moods, "")
            if cand and _norm(cand) not in used_names:
                label = cand
        if not label:
            ar_cnt = Counter(artist_by_tid.get(node_records[idx]["id"], "") for idx in mem)
            top_a = next((a for a, _ in ar_cnt.most_common(3) if a and _norm(a) not in used_names), "")
            label = top_a or f"Зона {g_idx}"

        label = label[:28].strip()
        if _norm(label) in used_names:
            # Disambiguate cleanly with top distinguishing tag or artist
            ar_cnt = Counter(artist_by_tid.get(node_records[idx]["id"], "") for idx in mem)
            extra = next((a for a, _ in ar_cnt.most_common(3) if a and _norm(a) != _norm(label)), str(g_idx))
            label = f"{label} · {extra}"[:28]
        used_names.add(_norm(label))

        cx = sum(xs[i] for i in mem) / len(mem)
        cy = sum(ys[i] for i in mem) / len(mem)

        # Find an open gap near (cx, cy) away from covers and other region labels
        best_rx, best_ry = max(95.0, min(1305.0, cx)), max(48.0, min(630.0, cy - 64.0))
        best_gap_score = -1e9
        for rad in (58.0, 82.0, 108.0, 0.0):
            angles = (0.0,) if rad == 0.0 else [2.0 * math.pi * k / 12.0 for k in range(12)]
            for ang in angles:
                rx = max(95.0, min(1305.0, cx + rad * math.cos(ang)))
                ry = max(48.0, min(630.0, cy + rad * math.sin(ang)))
                min_node_d = min(math.hypot(rx - xs[i], ry - ys[i]) for i in range(n))
                min_lbl_d = min((math.hypot(rx - px, ry - py) for px, py in placed_xy), default=300.0)
                penalty = 0.0 if min_lbl_d >= 130.0 else (130.0 - min_lbl_d) * 1.5
                score = min(min_node_d, 110.0) - 0.14 * math.hypot(rx - cx, ry - cy) - penalty
                if score > best_gap_score:
                    best_gap_score = score
                    best_rx, best_ry = rx, ry

        placed_xy.append((best_rx, best_ry))
        regions.append(
            {
                "name": label,
                "x": round(best_rx, 1),
                "y": round(best_ry, 1),
                "cluster_id": cid,
            }
        )
        for idx in mem:
            node_regions[idx] = label

    return regions, node_regions


def get_wave_map(
    db: sqlite3.Connection,
    c: dict[str, Any],
    playable: bool,
    excluded: set[int] | list[int],
    tail: list[int],
    context: list[tuple[int, float]],
    learned: dict[str, float],
    *,
    current_id: int | None = None,
    pinned: list[dict[str, Any]] | None = None,
    artist_limit: int = 2,
    limit: int = 34,
    now: float | None = None,
    preset_vector: list[float] | None = None,
) -> dict[str, Any]:
    """Compute an interactive 1400x680 Wave Recommendation Map.

    - Preserves all pinned nodes (`current_id` + drawn route) at their exact `(x, y)`
      coordinates, order, and presence across refreshes and mode changes.
    - Refreshes ONLY free nodes from the active wave (`engine.rank`) enforcing `artist_limit`
      on free nodes only.
    - Projects tracks semantically into 2D (`[80, 1320] x [70, 610]`) and runs deterministic
      collision-free force relaxation (`dist >= 108px`) with pinned nodes strictly fixed.
    - Returns `{nodes, regions, mode, vibe, stats}` (decoupled from Flask; `app.py` hydrates `track`).
    """
    import engine  # lazy import avoids circular dependency

    now = now if now is not None else time.time()
    req_limit = max(1, min(80, int(limit or 34)))
    art_lim = max(0, int(artist_limit)) if artist_limit is not None else 2

    # 1. Parse and validate pinned nodes (preserving exact order & coordinates)
    raw_pinned: list[dict[str, Any]] = []
    seen_pinned: set[int] = set()
    for item in pinned or []:
        if not isinstance(item, dict) or item.get("id") is None:
            continue
        try:
            tid = int(item["id"])
        except (TypeError, ValueError):
            continue
        if tid in seen_pinned:
            continue
        seen_pinned.add(tid)
        rx, ry = item.get("x"), item.get("y")
        has_xy = (
            isinstance(rx, (int, float))
            and not isinstance(rx, bool)
            and math.isfinite(rx)
            and isinstance(ry, (int, float))
            and not isinstance(ry, bool)
            and math.isfinite(ry)
        )
        px, py = _clamp_board(float(rx), float(ry)) if has_xy else (None, None)
        raw_pinned.append({"id": tid, "x": px, "y": py, "has_xy": has_xy})

    if current_id is not None:
        try:
            cid_int = int(current_id)
        except (TypeError, ValueError):
            cid_int = None
        if cid_int is not None and cid_int not in seen_pinned:
            seen_pinned.add(cid_int)
            raw_pinned.insert(0, {"id": cid_int, "x": 700.0, "y": 340.0, "has_xy": True})

    # Verify pinned track IDs exist in DB (never drop due to mode/novelty/playable/artist_limit)
    existing_pinned: list[dict[str, Any]] = []
    if raw_pinned:
        ph = ",".join("?" * len(raw_pinned))
        valid_ids = {
            int(r[0])
            for r in db.execute(
                f"select id from tracks where id in ({ph})", tuple(p["id"] for p in raw_pinned)
            )
        }
        existing_pinned = [p for p in raw_pinned if p["id"] in valid_ids]

    pinned_ids = {p["id"] for p in existing_pinned}

    # 2. Rank fresh wave candidates excluding already-pinned IDs
    rank_excluded = {int(x) for x in (excluded or ())} | pinned_ids
    rank_count = max(req_limit * 2, 60)
    rank_cfg = dict(c)
    if rank_cfg.get("spacing", 0) > 2:
        rank_cfg["spacing"] = 2

    ranked_rows: list[dict[str, Any]] = []
    stats: dict[str, Any] = {}
    try:
        ranked_rows, raw_stats = engine.rank(
            db,
            rank_cfg,
            playable,
            rank_excluded,
            list(tail or []),
            list(context or []),
            rank_count,
            learned,
            now=now,
            preset_vector=preset_vector,
        )
        stats = dict(raw_stats)
    except ValueError:
        # e.g. empty source on a tiny DB; still return pinned nodes gracefully
        ranked_rows = []
        stats = {}

    # 3. Filter free nodes by `artist_limit` (free nodes ONLY; pinned nodes are never dropped)
    free_slots = max(0, req_limit - len(existing_pinned))
    cand_ids = [int(r["id"]) for r in ranked_rows]
    cand_artist: dict[int, str] = {}
    if cand_ids:
        ph = ",".join("?" * len(cand_ids))
        for tid, artist in db.execute(
            f"select id, artist from tracks where id in ({ph})", tuple(cand_ids)
        ):
            cand_artist[int(tid)] = _norm(artist)

    selected_free: list[dict[str, Any]] = []
    free_artist_counts: Counter[str] = Counter()
    for row in ranked_rows:
        if len(selected_free) >= free_slots:
            break
        tid = int(row["id"])
        if tid in pinned_ids:
            continue
        an = cand_artist.get(tid, "")
        if art_lim > 0 and an and free_artist_counts[an] >= art_lim:
            continue
        if an:
            free_artist_counts[an] += 1
        selected_free.append(row)

    vibe_summary = session_vibe_summary(db, context)

    # Combine pinned + free node records
    node_records: list[dict[str, Any]] = []
    for p in existing_pinned:
        node_records.append(
            {
                "id": p["id"],
                "pinned": True,
                "fixed_x": p["x"],
                "fixed_y": p["y"],
                "has_xy": p["has_xy"],
                "why": {},
                "cluster_id": None,
            }
        )
    for row in selected_free:
        node_records.append(
            {
                "id": int(row["id"]),
                "pinned": False,
                "fixed_x": None,
                "fixed_y": None,
                "has_xy": False,
                "why": row,
                "cluster_id": None,
            }
        )

    if not node_records:
        return {
            "nodes": [],
            "regions": [],
            "mode": c.get("mode", "mix"),
            "vibe": vibe_summary,
            "stats": stats,
        }

    # 4. Load lightweight features ONLY for visible tracks (<= 80 tracks, < 3ms)
    vis_ids = [r["id"] for r in node_records]
    ph = ",".join("?" * len(vis_ids))

    artist_by_tid: dict[int, str] = {}
    meta_by_tid: dict[int, dict[str, Any]] = {}
    for tid, artist, raw_meta in db.execute(
        f"select id, artist, meta from tracks where id in ({ph})", tuple(vis_ids)
    ):
        artist_by_tid[int(tid)] = artist
        try:
            meta_by_tid[int(tid)] = json.loads(raw_meta or "{}")
        except (ValueError, TypeError):
            meta_by_tid[int(tid)] = {}

    emb_by_tid: dict[int, dict[str, Any]] = {}
    if table_exists(db, "embeddings"):
        try:
            for tid, model, dim, vec, mood_vec, mx, my, cid in db.execute(
                f"select tid, model, dim, vec, mood_vec, map_x, map_y, cluster_id from embeddings where tid in ({ph})",
                tuple(vis_ids),
            ):
                emb_by_tid[int(tid)] = {
                    "model": model or "",
                    "dim": int(dim or 0),
                    "vec": unpack_f16(vec, dim),
                    "mood_vec": unpack_f16(mood_vec),
                    "map_x": float(mx) if mx is not None else None,
                    "map_y": float(my) if my is not None else None,
                    "cluster_id": int(cid) if cid is not None else None,
                }
        except sqlite3.Error:
            pass

    cluster_names: dict[int, str] = {}
    if table_exists(db, "clusters"):
        try:
            cluster_names = {
                int(r[0]): str(r[1]) for r in db.execute("select id, name from clusters").fetchall()
            }
        except sqlite3.Error:
            pass

    tags_by_tid: dict[int, dict[str, float]] = defaultdict(dict)
    if table_exists(db, "track_tags"):
        try:
            for tid, tag, w in db.execute(
                f"select tid, tag, weight from track_tags where tid in ({ph})", tuple(vis_ids)
            ):
                nt = _norm(tag)
                if nt:
                    tags_by_tid[int(tid)][nt] = max(tags_by_tid[int(tid)].get(nt, 0.0), float(w or 0.5))
        except sqlite3.Error:
            pass

    lists_by_tid: dict[int, set[int]] = defaultdict(set)
    try:
        for pid, tid in db.execute(
            f"select pid, tid from items where tid in ({ph})", tuple(vis_ids)
        ):
            lists_by_tid[int(tid)].add(int(pid))
    except sqlite3.Error:
        pass

    vis_set = set(vis_ids)
    vis_links: dict[int, list[tuple[int, float]]] = defaultdict(list)
    try:
        for s_id, c_id, st in db.execute(
            f"select seed, candidate, strength from links where seed in ({ph}) or candidate in ({ph})",
            tuple(vis_ids) + tuple(vis_ids),
        ):
            if s_id in vis_set and c_id in vis_set and s_id != c_id:
                w = float(st or 0.5)
                vis_links[int(s_id)].append((int(c_id), w))
                vis_links[int(c_id)].append((int(s_id), w))
    except sqlite3.Error:
        pass

    # Build sparse semantic feature vectors + 7-axis mood dicts for visible tracks
    feat_vecs: list[dict[str, float]] = []
    mood_by_tid: dict[int, dict[str, float]] = {}
    for rec in node_records:
        tid = rec["id"]
        e = emb_by_tid.get(tid)
        if e and e["cluster_id"] is not None:
            rec["cluster_id"] = e["cluster_id"]
        meta = meta_by_tid.get(tid, {})
        t_tags = tags_by_tid.get(tid)
        m_vec = e["mood_vec"] if e else None
        mood = _extract_mood(meta, t_tags, m_vec)
        mood_by_tid[tid] = mood

        fv: dict[str, float] = {}
        if rec["cluster_id"] is not None:
            fv[f"cl:{rec['cluster_id']}"] = 1.4
        na = _norm(artist_by_tid.get(tid, ""))
        if na:
            fv[f"ar:{na}"] = 0.7
        for tg, tw in (t_tags or {}).items():
            fv[f"tg:{tg}"] = 1.0 * tw
        for g in _terms(meta.get("genre")):
            fv[f"tg:{g}"] = max(fv.get(f"tg:{g}", 0.0), 0.85)
        for pid in lists_by_tid.get(tid, ()):
            fv[f"pl:{pid}"] = 0.65
        for ax, mv in mood.items():
            fv[f"md:{ax}"] = 0.65 * (mv - 0.5)
        for nb, st in vis_links.get(tid, ())[:6]:
            fv[f"lk:{min(tid, nb)}:{max(tid, nb)}"] = 0.5 * st
        dense_vec = e["vec"] if (e and e["vec"]) else (meta.get("vector") if isinstance(meta.get("vector"), list) else None)
        if dense_vec:
            dn = math.hypot(*dense_vec)
            if dn > 1e-12:
                sc = 1.1 / dn
                for d_idx, d_val in enumerate(dense_vec[:64]):
                    if abs(d_val) > 1e-4:
                        fv[f"ev:{d_idx}"] = d_val * sc
        feat_vecs.append(_l2_normalize_sparse(fv))

    # 5. Initial 2D layout in [110, 1290] x [100, 580] using existing map_x/map_y or fast local PCA
    n = len(node_records)
    raw_coords: list[tuple[float, float] | None] = []
    have_emb_xy = 0
    for rec in node_records:
        e = emb_by_tid.get(rec["id"])
        if e and e["map_x"] is not None and e["map_y"] is not None:
            raw_coords.append((e["map_x"], e["map_y"]))
            have_emb_xy += 1
        else:
            raw_coords.append(None)

    pca_coords = _power_iteration_pca_2d(
        feat_vecs,
        [rec["cluster_id"] for rec in node_records],
        seed=42,
        iters=10,
    )

    # Combine existing map_x/map_y (when present & non-degenerate) with PCA fallback
    use_emb_coords = have_emb_xy >= max(2, n // 2)
    if use_emb_coords:
        valid_xs = [xy[0] for xy in raw_coords if xy is not None]
        valid_ys = [xy[1] for xy in raw_coords if xy is not None]
        span_x = max(valid_xs) - min(valid_xs)
        span_y = max(valid_ys) - min(valid_ys)
        if span_x < 1e-4 and span_y < 1e-4:
            use_emb_coords = False

    norm_x: list[float] = []
    norm_y: list[float] = []
    if use_emb_coords:
        valid_xs = [xy[0] for xy in raw_coords if xy is not None]
        valid_ys = [xy[1] for xy in raw_coords if xy is not None]
        min_x, max_x = min(valid_xs), max(valid_xs)
        min_y, max_y = min(valid_ys), max(valid_ys)
        mid_x, half_x = 0.5 * (min_x + max_x), max(0.5 * (max_x - min_x), 0.15)
        mid_y, half_y = 0.5 * (min_y + max_y), max(0.5 * (max_y - min_y), 0.15)
        for idx, xy in enumerate(raw_coords):
            if xy is not None:
                nx = max(-1.0, min(1.0, (xy[0] - mid_x) / half_x))
                ny = max(-1.0, min(1.0, (xy[1] - mid_y) / half_y))
            else:
                nx, ny = pca_coords[idx]
            norm_x.append(nx)
            norm_y.append(ny)
    else:
        for nx, ny in pca_coords:
            norm_x.append(nx)
            norm_y.append(ny)

    xs: list[float] = []
    ys: list[float] = []
    fixed_mask: list[bool] = []
    for idx, rec in enumerate(node_records):
        if rec["pinned"] and rec["has_xy"]:
            xs.append(float(rec["fixed_x"]))
            ys.append(float(rec["fixed_y"]))
            fixed_mask.append(True)
        else:
            bx = 700.0 + norm_x[idx] * 560.0
            by = 340.0 + norm_y[idx] * 235.0
            bx, by = _clamp_board(bx, by)
            xs.append(bx)
            ys.append(by)
            fixed_mask.append(False)

    # Precompute semantic similarity pairs for gentle grouping during relaxation
    sim_pairs: list[tuple[int, int, float]] = []
    for i in range(n):
        ei = emb_by_tid.get(node_records[i]["id"])
        vi = ei["vec"] if ei else None
        mi = ei["model"] if ei else ""
        for j in range(i + 1, n):
            ej = emb_by_tid.get(node_records[j]["id"])
            vj = ej["vec"] if ej else None
            mj = ej["model"] if ej else ""
            s = _wave_map_node_similarity(
                feat_vecs[i],
                feat_vecs[j],
                node_records[i]["cluster_id"],
                node_records[j]["cluster_id"],
                vi,
                vj,
                mi,
                mj,
            )
            if s >= 0.35:
                sim_pairs.append((i, j, s))

    # 6. Deterministic collision-free force relaxation (pinned nodes strictly immobile!)
    _relax_wave_map_positions(xs, ys, fixed_mask, sim_pairs)

    # 7. Compute 4-7 crisp region labels in open gaps
    regions, node_regions = _build_wave_regions(
        node_records,
        xs,
        ys,
        cluster_names,
        tags_by_tid,
        meta_by_tid,
        mood_by_tid,
        artist_by_tid,
    )

    nodes_out = [
        {
            "id": rec["id"],
            "x": round(xs[idx], 1),
            "y": round(ys[idx], 1),
            "pinned": bool(rec["pinned"]),
            "cluster_id": rec["cluster_id"],
            "region": node_regions[idx],
            "why": rec["why"],
        }
        for idx, rec in enumerate(node_records)
    ]

    return {
        "nodes": nodes_out,
        "regions": regions,
        "mode": c.get("mode", "mix"),
        "vibe": vibe_summary,
        "stats": stats,
    }
