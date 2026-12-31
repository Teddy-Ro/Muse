"""Compact pure-Python sequential neural recommender (`neural` signal for Muse Flow).

Architecture:
- Multi-modal 40-dim input sketch per track combining L2-normalized audio embeddings
  (CLAP / spectral `embeddings.vec` or `meta.vector`), 7-axis mood vectors, and signed
  feature-hashed semantic tokens (artist, tags, genres, themed playlists, graph links)
  so both local audio tracks and unplayed `candidate=1` discovery tracks share one space.
- Trainable 2-layer Residual SiLU Item Tower: R^40 -> R^28 -> R^20 (L2-normalized).
- Causal Scaled Dot-Product Attention + Time-of-Day Conditioning + 2-layer Residual SiLU
  Context Tower over the listener's recent interaction sequence (`events` + live session
  `context` + queue `tail`), distinguishing positive (`boost`/`more`, `like`, `repeat`,
  `finish`) and negative (`skip`, `less`, `dislike`) steps.
- Cold-start pretraining on playlist sequences and 2-hop similarity chains + real-history
  fine-tuning with hard session negatives via analytical backpropagation and Adam.
- Zero external dependencies (< 5 MB RAM, ~2-4 ms inference across 5,000 tracks on VPS).
"""

from __future__ import annotations

import hashlib
import json
import math
import random
import re
import sqlite3
import time
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime
from typing import Any

from .recsys_v2 import (
    GENERIC_PLAYLIST_NAMES,
    load_embeddings_map,
    load_tags_map,
    table_exists,
)

IN_DIM = 40
HID_DIM = 28
LAT_DIM = 20
TIME_DIM = 4
AUDIO_SLOTS = 20
MOOD_SLOTS = 7
TOKEN_SLOTS = 13  # 20 + 7 + 13 = 40
MODEL_SETTINGS_KEY = "neural_seq_v1"

ACTION_GATES: dict[str, float] = {
    "more": 1.25,
    "boost": 1.25,
    "like": 1.05,
    "repeat": 0.90,
    "finish": 0.68,
    "play": 0.30,
    "leave": 0.08,
    "skip": -0.58,
    "less": -0.82,
    "dislike": -1.05,
}
POSITIVE_ACTIONS = frozenset({"more", "boost", "like", "repeat", "finish"})
NEGATIVE_ACTIONS = frozenset({"skip", "less", "dislike"})

# Bounded process-local cache keyed by (db_identity, model_updated, track_count)
_RUNTIME_CACHE: dict[str, Any] = {
    "sig": None,
    "item_vecs": {},
    "has_evidence": set(),
    "params": None,
}


def _norm(text: str | None) -> str:
    return " ".join(unicodedata.normalize("NFKC", str(text or "")).casefold().split())


def _clamp(val: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, float(val)))


def _sigmoid(x: float) -> float:
    if x >= 0.0:
        z = math.exp(-min(x, 40.0))
        return 1.0 / (1.0 + z)
    z = math.exp(max(x, -40.0))
    return z / (1.0 + z)


def _silu_and_grad(x: float) -> tuple[float, float]:
    s = _sigmoid(x)
    val = x * s
    grad = s * (1.0 + x * (1.0 - s))
    return val, grad


def _l2_norm_with_cache(vec: list[float]) -> tuple[list[float], float]:
    nrm = math.hypot(*vec)
    if nrm <= 1e-9:
        return [0.0] * len(vec), 0.0
    inv = 1.0 / nrm
    return [v * inv for v in vec], nrm


def _l2_backward(grad_out: list[float], normed: list[float], raw_norm: float) -> list[float]:
    if raw_norm <= 1e-9:
        return [0.0] * len(grad_out)
    dot_gn = math.sumprod(grad_out, normed)
    inv = 1.0 / raw_norm
    return [(g - normed[i] * dot_gn) * inv for i, g in enumerate(grad_out)]


def _token_slot_sign(token: str) -> tuple[int, float]:
    digest = hashlib.blake2b(token.encode("utf-8"), digest_size=4).digest()
    h = int.from_bytes(digest, "little")
    slot = AUDIO_SLOTS + MOOD_SLOTS + (h % TOKEN_SLOTS)
    sign = 1.0 if (h & 0x10000) == 0 else -1.0
    return slot, sign


def _audio_slot_sign(dim_idx: int) -> tuple[int, float]:
    # Fast deterministic Universal Hash for CountSketch projection into AUDIO_SLOTS
    h = ((dim_idx + 1) * 2654435761) & 0xFFFFFFFF
    slot = h % AUDIO_SLOTS
    sign = 1.0 if ((h >> 17) & 1) == 0 else -1.0
    return slot, sign


def _time_features(ts: float | None) -> list[float]:
    dt = datetime.fromtimestamp(ts if ts and ts > 0 else time.time())
    hour = dt.hour + dt.minute / 60.0
    ang = 2.0 * math.pi * hour / 24.0
    weekend = 1.0 if dt.weekday() >= 5 else -1.0
    return [math.sin(ang), math.cos(ang), weekend, 1.0]


def build_multimodal_inputs(db: sqlite3.Connection) -> tuple[dict[int, list[float]], set[int]]:
    """Construct 40-dim L2-normalized multi-modal input vectors for all tracks in DB."""
    emb_map = load_embeddings_map(db)
    tags_map = load_tags_map(db)

    pl_names = dict(db.execute("select id, name from lists").fetchall()) if table_exists(db, "lists") else {}
    lists_by_tid: defaultdict[int, list[int]] = defaultdict(list)
    pl_sizes: Counter[int] = Counter()
    if table_exists(db, "items"):
        for pid, tid in db.execute("select pid, tid from items"):
            lists_by_tid[int(tid)].append(int(pid))
            pl_sizes[int(pid)] += 1

    links_by_tid: defaultdict[int, list[tuple[int, float]]] = defaultdict(list)
    if table_exists(db, "links"):
        for s_id, c_id, strength in db.execute("select seed, candidate, strength from links"):
            st = float(strength or 0.0)
            if st > 0.15:
                links_by_tid[int(s_id)].append((int(c_id), st))
                links_by_tid[int(c_id)].append((int(s_id), st * 0.85))

    rows = db.execute("select id, artist, meta from tracks where not disliked and not reported").fetchall()
    total_tracks = max(1, len(rows))
    artist_counts = Counter(_norm(r[1]) for r in rows if r[1])

    inputs: dict[int, list[float]] = {}
    evidenced: set[int] = set()

    for tid_raw, artist, raw_meta in rows:
        tid = int(tid_raw)
        vec = [0.0] * IN_DIM
        rich = False

        try:
            meta = json.loads(raw_meta or "{}")
            if not isinstance(meta, dict):
                meta = {}
        except ValueError:
            meta = {}

        e_info = emb_map.get(tid)
        dense = (
            e_info["vec"]
            if (e_info and e_info.get("vec"))
            else (meta.get("vector") if isinstance(meta.get("vector"), list) else None)
        )
        if dense:
            dn = math.hypot(*dense)
            if dn > 1e-9:
                rich = True
                inv_dn = 1.0 / dn
                for idx, val in enumerate(dense):
                    if abs(val) > 1e-5:
                        slot, sign = _audio_slot_sign(idx)
                        vec[slot] += sign * (float(val) * inv_dn)

        # 7-axis centered mood representation
        mv = e_info.get("mood_vec") if e_info else None
        if mv and len(mv) >= 7:
            rich = True
            for k in range(7):
                vec[AUDIO_SLOTS + k] = (float(mv[k]) - 0.5) * 1.15
        else:
            if isinstance(meta.get("energy"), (int, float)):
                rich = True
                vec[AUDIO_SLOTS + 4] = (float(meta["energy"]) - 0.5) * 1.15
            if isinstance(meta.get("valence"), (int, float)):
                rich = True
                vec[AUDIO_SLOTS + 5] = (float(meta["valence"]) - 0.5) * 1.15

        # Semantic tokens: artist, tags, genres, themed playlists, top graph neighbours
        na = _norm(artist)
        if na:
            slot, sign = _token_slot_sign(f"ar:{na}")
            vec[slot] += sign * 0.65
            if artist_counts[na] >= 2:
                rich = True

        t_tags = tags_map.get(tid)
        if t_tags:
            rich = True
            for tg, tw in t_tags.items():
                slot, sign = _token_slot_sign(f"tg:{tg}")
                vec[slot] += sign * (0.85 * float(tw))

        raw_genre = meta.get("genre")
        if raw_genre:
            rich = True
            for part in re.split(r"[,;/]", str(raw_genre)):
                gt = _norm(part)
                if gt:
                    slot, sign = _token_slot_sign(f"tg:{gt}")
                    vec[slot] += sign * 0.70

        for pid in lists_by_tid.get(tid, ()):
            pname = _norm(pl_names.get(pid, ""))
            is_generic = pname in GENERIC_PLAYLIST_NAMES
            sz = max(1, pl_sizes[pid])
            pw = (0.25 if is_generic else 0.75) * min(1.0, math.log1p(total_tracks / sz) / 3.0)
            if pw > 0.08:
                rich = True
                slot, sign = _token_slot_sign(f"pl:{pid}")
                vec[slot] += sign * pw

        nbs = links_by_tid.get(tid)
        if nbs:
            rich = True
            top_nbs = sorted(nbs, key=lambda kv: kv[1], reverse=True)[:5]
            for nb_id, st in top_nbs:
                slot, sign = _token_slot_sign(f"nb:{nb_id}")
                vec[slot] += sign * (0.45 * st)

        normed, nrm = _l2_norm_with_cache(vec)
        if nrm > 1e-9:
            inputs[tid] = normed
            if rich:
                evidenced.add(tid)

    return inputs, evidenced


def _init_params(seed: int = 2026) -> dict[str, Any]:
    rng = random.Random(seed)
    s_in = 1.0 / math.sqrt(IN_DIM)
    s_hid = 1.0 / math.sqrt(HID_DIM)
    s_lat = 1.0 / math.sqrt(LAT_DIM)

    # Orthogonal-ish skip projection + small random MLP residual weights
    wp = [
        [
            (0.65 if j == i else 0.0) + rng.gauss(0.0, 0.22 * s_in)
            for j in range(IN_DIM)
        ]
        for i in range(LAT_DIM)
    ]
    w1 = [[rng.gauss(0.0, s_in) for _ in range(IN_DIM)] for _ in range(HID_DIM)]
    b1 = [0.0] * HID_DIM
    w2 = [[rng.gauss(0.0, 0.35 * s_hid) for _ in range(HID_DIM)] for _ in range(LAT_DIM)]

    u1 = [[rng.gauss(0.0, s_lat) for _ in range(LAT_DIM)] for _ in range(HID_DIM)]
    d1 = [0.0] * HID_DIM
    u2 = [[rng.gauss(0.0, 0.35 * s_hid) for _ in range(HID_DIM)] for _ in range(LAT_DIM)]

    wt = [[rng.gauss(0.0, 0.18) for _ in range(TIME_DIM)] for _ in range(LAT_DIM)]
    attn_scale = [1.0] * LAT_DIM

    return {
        "version": 1,
        "wp": wp,
        "w1": w1,
        "b1": b1,
        "w2": w2,
        "u1": u1,
        "d1": d1,
        "u2": u2,
        "wt": wt,
        "attn_scale": attn_scale,
        "decay": 0.20,
        "temp": 3.6,
        "trained_events": 0,
        "trained_samples": 0,
        "loss": 0.0,
        "updated": 0.0,
    }


def _forward_item(phi: list[float], params: dict[str, Any]) -> tuple[list[float], dict[str, Any]]:
    wp, w1, b1, w2 = params["wp"], params["w1"], params["b1"], params["w2"]
    pre1 = [math.sumprod(w1[r], phi) + b1[r] for r in range(HID_DIM)]
    act1 = [0.0] * HID_DIM
    d_act1 = [0.0] * HID_DIM
    for r in range(HID_DIM):
        act1[r], d_act1[r] = _silu_and_grad(pre1[r])
    raw = [math.sumprod(wp[o], phi) + math.sumprod(w2[o], act1) for o in range(LAT_DIM)]
    h, raw_norm = _l2_norm_with_cache(raw)
    return h, {"phi": phi, "act1": act1, "d_act1": d_act1, "h": h, "raw_norm": raw_norm}


def _forward_item_fast(phi: list[float], params: dict[str, Any]) -> list[float]:
    wp, w1, b1, w2 = params["wp"], params["w1"], params["b1"], params["w2"]
    act1 = [0.0] * HID_DIM
    for r in range(HID_DIM):
        x = math.sumprod(w1[r], phi) + b1[r]
        act1[r] = x * _sigmoid(x)
    raw = [math.sumprod(wp[o], phi) + math.sumprod(w2[o], act1) for o in range(LAT_DIM)]
    nrm = math.hypot(*raw)
    if nrm <= 1e-9:
        return [0.0] * LAT_DIM
    inv = 1.0 / nrm
    return [v * inv for v in raw]


def _forward_context(
    seq_h: list[tuple[list[float], float]],
    t_vec: list[float],
    params: dict[str, Any],
) -> tuple[list[float], dict[str, Any]]:
    wt = params["wt"]
    u1, d1, u2 = params["u1"], params["d1"], params["u2"]
    attn_scale = params["attn_scale"]
    decay = float(params.get("decay", 0.20))

    q_time = [math.sumprod(wt[o], t_vec) for o in range(LAT_DIM)]

    # Anchor query on latest positive step (or fallback to latest step with flipped polarity)
    anchor_h = None
    for h_vec, gate in reversed(seq_h):
        if gate > 0:
            anchor_h = h_vec
            break
    if anchor_h is None:
        last_h, last_g = seq_h[-1]
        sign = 1.0 if last_g >= 0 else -0.5
        anchor_h = [v * sign for v in last_h]

    q_raw = [anchor_h[o] + 0.35 * q_time[o] for o in range(LAT_DIM)]
    q, _ = _l2_norm_with_cache(q_raw)

    inv_sqrt = 1.0 / math.sqrt(LAT_DIM)
    L = len(seq_h)
    logits = []
    for idx, (h_vec, gate) in enumerate(seq_h):
        sim = sum(attn_scale[o] * q[o] * h_vec[o] for o in range(LAT_DIM)) * inv_sqrt
        logits.append(sim - decay * (L - 1 - idx) + 0.30 * abs(gate))

    m_log = max(logits)
    exps = [math.exp(x - m_log) for x in logits]
    denom = sum(exps) or 1.0
    weights = [e / denom for e in exps]

    c = [0.20 * q_time[o] for o in range(LAT_DIM)]
    for w_m, (h_vec, gate) in zip(weights, seq_h):
        wg = w_m * gate
        for o in range(LAT_DIM):
            c[o] += wg * h_vec[o]

    pre = [math.sumprod(u1[r], c) + d1[r] for r in range(HID_DIM)]
    act = [0.0] * HID_DIM
    d_act = [0.0] * HID_DIM
    for r in range(HID_DIM):
        act[r], d_act[r] = _silu_and_grad(pre[r])

    u_raw = [c[o] + math.sumprod(u2[o], act) for o in range(LAT_DIM)]
    u, u_norm = _l2_norm_with_cache(u_raw)
    return u, {
        "t_vec": t_vec,
        "weights": weights,
        "c": c,
        "act": act,
        "d_act": d_act,
        "u": u,
        "u_norm": u_norm,
    }


def _extract_training_samples(
    db: sqlite3.Connection,
    valid_ids: set[int],
    *,
    rng: random.Random,
    max_samples: int = 900,
) -> tuple[list[tuple[list[tuple[int, float]], list[float], int, int, float]], int]:
    """Build sequential training pairs from real `events`, themed playlists, and 2-hop graph chains."""
    all_ids = sorted(valid_ids)
    if len(all_ids) < 4:
        return [], 0

    samples: list[tuple[list[tuple[int, float]], list[float], int, int, float]] = []

    # 1. Real chronological event sequences (highest priority & weight = 2.5)
    event_count = 0
    if table_exists(db, "events"):
        ev_rows = db.execute(
            """select tid, action, at from events
               where action in ('more','like','repeat','finish','play','skip','less','dislike')
               order by at asc, id asc limit 3000"""
        ).fetchall()
        event_count = len(ev_rows)
        cleaned_ev: list[tuple[int, float, float]] = []
        for r in ev_rows:
            tid = int(r[0])
            if tid not in valid_ids:
                continue
            act = str(r[1] or "")
            gate = ACTION_GATES.get(act)
            if gate is None:
                continue
            at = float(r[2] or 0.0)
            # Collapse duplicate consecutive play+finish on same track within 10 min
            if cleaned_ev and cleaned_ev[-1][0] == tid and abs(at - cleaned_ev[-1][2]) <= 600:
                if abs(gate) > abs(cleaned_ev[-1][1]):
                    cleaned_ev[-1] = (tid, gate, at)
                continue
            cleaned_ev.append((tid, gate, at))

        neg_pool = [tid for tid, g, _ in cleaned_ev if g <= -0.5]
        for idx in range(2, len(cleaned_ev)):
            target_tid, target_gate, target_at = cleaned_ev[idx]
            if target_gate < 0.60:
                continue
            prefix_raw = cleaned_ev[max(0, idx - 10) : idx]
            prefix = [(tid, g) for tid, g, _ in prefix_raw if tid != target_tid][-8:]
            if len(prefix) < 2:
                continue
            # Prefer real nearby skipped/disliked track as hard negative when available
            hard_neg = None
            for look in range(max(0, idx - 6), min(len(cleaned_ev), idx + 6)):
                cand_neg, cg, _ = cleaned_ev[look]
                if cg <= -0.5 and cand_neg != target_tid:
                    hard_neg = cand_neg
                    break
            neg_tid = hard_neg if hard_neg is not None else (
                rng.choice(neg_pool) if neg_pool and rng.random() < 0.45 else rng.choice(all_ids)
            )
            if neg_tid == target_tid:
                neg_tid = all_ids[(all_ids.index(target_tid) + 1) % len(all_ids)]
            samples.append((prefix, _time_features(target_at), target_tid, neg_tid, 2.5))

    # 2. Cold-start pretraining sequences from themed playlists
    if table_exists(db, "lists") and table_exists(db, "items"):
        pl_names = {int(r[0]): _norm(r[1]) for r in db.execute("select id, name from lists")}
        by_pl: defaultdict[int, list[int]] = defaultdict(list)
        for pid, tid in db.execute("select pid, tid from items order by rowid asc"):
            itid = int(tid)
            if itid in valid_ids:
                by_pl[int(pid)].append(itid)

        neutral_time = [0.0, 0.0, 0.0, 1.0]
        for pid, tids in by_pl.items():
            if len(tids) < 3:
                continue
            w_pl = 0.45 if pl_names.get(pid, "") in GENERIC_PLAYLIST_NAMES else 1.0
            pl_set = set(tids)
            non_pl = [x for x in all_ids if x not in pl_set] or all_ids
            stride = max(1, len(tids) // 35)
            for idx in range(2, len(tids), stride):
                pos_tid = tids[idx]
                prefix = [(t, 0.80) for t in tids[max(0, idx - 5) : idx] if t != pos_tid]
                if len(prefix) < 2:
                    continue
                cand_negs = [x for x in non_pl if x != pos_tid] or [x for x in all_ids if x != pos_tid]
                if cand_negs:
                    samples.append((prefix, neutral_time, pos_tid, rng.choice(cand_negs), w_pl))

    # 3. 2-hop similarity graph transitions (`seed -> mid -> target`)
    if table_exists(db, "links") and len(samples) < max_samples:
        adj: defaultdict[int, list[tuple[int, float]]] = defaultdict(list)
        for s_id, c_id, st in db.execute(
            "select seed, candidate, strength from links where strength >= 0.35 order by strength desc limit 4000"
        ):
            si, ci = int(s_id), int(c_id)
            if si in valid_ids and ci in valid_ids and si != ci:
                adj[si].append((ci, float(st)))
        neutral_time = [0.0, 0.0, 0.0, 1.0]
        seeds = list(adj.keys())
        rng.shuffle(seeds)
        for s_id in seeds[:250]:
            first_hops = adj[s_id][:4]
            for mid_id, st1 in first_hops:
                second_hops = adj.get(mid_id)
                if second_hops:
                    pos_tid, st2 = second_hops[0]
                    if pos_tid not in (s_id, mid_id):
                        linked_set = {s_id, mid_id, pos_tid, *(x for x, _ in first_hops)}
                        neg_tid = rng.choice(all_ids)
                        tries = 0
                        while neg_tid in linked_set and tries < 5:
                            neg_tid = rng.choice(all_ids)
                            tries += 1
                        if neg_tid not in linked_set:
                            w_g = 0.85 * min(1.0, 0.5 * (st1 + st2))
                            samples.append(([(s_id, 0.85), (mid_id, 0.90)], neutral_time, pos_tid, neg_tid, w_g))
                elif len(first_hops) >= 3:
                    # Co-linked siblings from same seed
                    m1, _ = first_hops[0]
                    pos_tid, _ = first_hops[1]
                    if pos_tid not in (s_id, m1):
                        neg_tid = rng.choice(all_ids)
                        if neg_tid not in (s_id, m1, pos_tid):
                            samples.append(([(s_id, 0.90), (m1, 0.80)], neutral_time, pos_tid, neg_tid, 0.75))
            if len(samples) >= max_samples * 2:
                break

    if len(samples) > max_samples:
        real_ev = [s for s in samples if s[4] >= 2.0]
        synth = [s for s in samples if s[4] < 2.0]
        rng.shuffle(synth)
        keep_real = real_ev[-min(len(real_ev), int(max_samples * 0.65)) :]
        samples = keep_real + synth[: max(0, max_samples - len(keep_real))]

    return samples, event_count


def _backprop_item(
    grad_h: list[float],
    cache: dict[str, Any],
    g_wp: list[list[float]],
    g_w1: list[list[float]],
    g_b1: list[float],
    g_w2: list[list[float]],
) -> None:
    d_raw = _l2_backward(grad_h, cache["h"], cache["raw_norm"])
    phi = cache["phi"]
    act1 = cache["act1"]
    d_act1 = cache["d_act1"]

    d_hid = [0.0] * HID_DIM
    for o in range(LAT_DIM):
        dro = d_raw[o]
        if abs(dro) < 1e-12:
            continue
        wp_row = g_wp[o]
        w2_row = g_w2[o]
        for j in range(IN_DIM):
            wp_row[j] += dro * phi[j]
        for r in range(HID_DIM):
            w2_row[r] += dro * act1[r]
    # Propagate through W2^T using current weights stored on cache if needed
    w2_cur = cache["w2_ref"]
    for r in range(HID_DIM):
        acc = 0.0
        for o in range(LAT_DIM):
            acc += d_raw[o] * w2_cur[o][r]
        d_pre1 = acc * d_act1[r]
        if abs(d_pre1) < 1e-12:
            continue
        g_b1[r] += d_pre1
        w1_row = g_w1[r]
        for j in range(IN_DIM):
            w1_row[j] += d_pre1 * phi[j]


def train_neural_seq(
    db: sqlite3.Connection,
    *,
    epochs: int = 4,
    lr: float = 0.018,
    l2_reg: float = 1e-4,
    max_samples: int = 750,
    seed: int = 2026,
    warm_start: bool = True,
) -> dict[str, Any]:
    """Train or fine-tune the sequential neural recommender and persist weights in `settings`."""
    inputs, evidenced = build_multimodal_inputs(db)
    valid_ids = evidenced if len(evidenced) >= 4 else set(inputs.keys())
    rng = random.Random(seed)
    samples, event_count = _extract_training_samples(
        db, valid_ids, rng=rng, max_samples=max_samples
    )

    params = load_neural_params(db) if warm_start else None
    if params is None:
        params = _init_params(seed=seed)

    if len(samples) < 3:
        params["trained_events"] = event_count
        params["trained_samples"] = len(samples)
        params["updated"] = round(time.time(), 3)
        _save_neural_params(db, params)
        return {
            "trained": False,
            "samples": len(samples),
            "events": event_count,
            "loss": 0.0,
        }

    # Adam first & second moment buffers for matrices and bias vectors
    mat_names = ("wp", "w1", "w2", "u1", "u2", "wt")
    vec_names = ("b1", "d1")
    m_mat = {
        k: [[0.0] * len(params[k][0]) for _ in range(len(params[k]))] for k in mat_names
    }
    v_mat = {
        k: [[0.0] * len(params[k][0]) for _ in range(len(params[k]))] for k in mat_names
    }
    m_vec = {k: [0.0] * len(params[k]) for k in vec_names}
    v_vec = {k: [0.0] * len(params[k]) for k in vec_names}

    beta1, beta2, eps = 0.9, 0.999, 1e-8
    step_num = 0
    temp = float(params.get("temp", 3.6))
    batch_size = 24
    last_epoch_loss = 0.0

    for ep in range(max(1, epochs)):
        rng.shuffle(samples)
        ep_loss = 0.0
        ep_weight = 0.0

        for b_start in range(0, len(samples), batch_size):
            batch = samples[b_start : b_start + batch_size]
            g_mat = {
                k: [[0.0] * len(params[k][0]) for _ in range(len(params[k]))] for k in mat_names
            }
            g_vec = {k: [0.0] * len(params[k]) for k in vec_names}
            b_weight = 0.0

            for prefix, t_vec, pos_tid, neg_tid, s_w in batch:
                seq_h: list[tuple[list[float], float]] = []
                seq_caches: list[tuple[dict[str, Any], float]] = []
                for p_tid, p_gate in prefix:
                    h_p, c_p = _forward_item(inputs[p_tid], params)
                    c_p["w2_ref"] = params["w2"]
                    seq_h.append((h_p, p_gate))
                    seq_caches.append((c_p, p_gate))

                u_vec, ctx_cache = _forward_context(seq_h, t_vec, params)
                h_pos, pos_cache = _forward_item(inputs[pos_tid], params)
                h_neg, neg_cache = _forward_item(inputs[neg_tid], params)
                pos_cache["w2_ref"] = params["w2"]
                neg_cache["w2_ref"] = params["w2"]

                margin = temp * (math.sumprod(u_vec, h_pos) - math.sumprod(u_vec, h_neg))
                prob = _sigmoid(margin)
                loss = -math.log(max(prob, 1e-12))
                ep_loss += s_w * loss
                ep_weight += s_w
                b_weight += s_w

                # dL / d(margin) = -(1 - prob) * s_w
                g_scale = -s_w * (1.0 - prob) * temp
                if abs(g_scale) < 1e-9:
                    continue

                grad_u = [g_scale * (h_pos[o] - h_neg[o]) for o in range(LAT_DIM)]
                grad_h_pos = [g_scale * u_vec[o] for o in range(LAT_DIM)]
                grad_h_neg = [-g_scale * u_vec[o] for o in range(LAT_DIM)]

                _backprop_item(
                    grad_h_pos, pos_cache, g_mat["wp"], g_mat["w1"], g_vec["b1"], g_mat["w2"]
                )
                _backprop_item(
                    grad_h_neg, neg_cache, g_mat["wp"], g_mat["w1"], g_vec["b1"], g_mat["w2"]
                )

                # Backprop through Context Tower (u -> u_raw -> U2, U1, d1, c -> Wt & sequence items)
                d_u_raw = _l2_backward(grad_u, ctx_cache["u"], ctx_cache["u_norm"])
                c_vec = ctx_cache["c"]
                c_act = ctx_cache["act"]
                c_d_act = ctx_cache["d_act"]
                d_c = list(d_u_raw)

                u2_cur = params["u2"]
                u1_cur = params["u1"]
                for o in range(LAT_DIM):
                    duo = d_u_raw[o]
                    for r in range(HID_DIM):
                        g_mat["u2"][o][r] += duo * c_act[r]

                for r in range(HID_DIM):
                    acc = sum(d_u_raw[o] * u2_cur[o][r] for o in range(LAT_DIM))
                    d_pre = acc * c_d_act[r]
                    if abs(d_pre) < 1e-12:
                        continue
                    g_vec["d1"][r] += d_pre
                    for o in range(LAT_DIM):
                        g_mat["u1"][r][o] += d_pre * c_vec[o]
                        d_c[o] += d_pre * u1_cur[r][o]

                for o in range(LAT_DIM):
                    d_qt = 0.20 * d_c[o]
                    for ti in range(TIME_DIM):
                        g_mat["wt"][o][ti] += d_qt * t_vec[ti]

                for w_m, (p_cache, p_gate) in zip(ctx_cache["weights"], seq_caches):
                    wg = w_m * p_gate
                    if abs(wg) < 1e-6:
                        continue
                    grad_hp = [wg * d_c[o] for o in range(LAT_DIM)]
                    _backprop_item(
                        grad_hp, p_cache, g_mat["wp"], g_mat["w1"], g_vec["b1"], g_mat["w2"]
                    )

            if b_weight <= 0.0:
                continue
            step_num += 1
            inv_bw = 1.0 / b_weight
            bc1 = 1.0 - beta1**step_num
            bc2 = 1.0 - beta2**step_num
            eff_lr = lr * (0.85**ep)

            for k in mat_names:
                W = params[k]
                G = g_mat[k]
                M = m_mat[k]
                V = v_mat[k]
                rows_n, cols_n = len(W), len(W[0])
                for r in range(rows_n):
                    wr, gr, mr, vr = W[r], G[r], M[r], V[r]
                    for col in range(cols_n):
                        g_val = gr[col] * inv_bw + l2_reg * wr[col]
                        mr[col] = beta1 * mr[col] + (1.0 - beta1) * g_val
                        vr[col] = beta2 * vr[col] + (1.0 - beta2) * (g_val * g_val)
                        m_hat = mr[col] / bc1
                        v_hat = vr[col] / bc2
                        wr[col] = round(wr[col] - eff_lr * m_hat / (math.sqrt(v_hat) + eps), 6)

            for k in vec_names:
                B = params[k]
                G = g_vec[k]
                M = m_vec[k]
                V = v_vec[k]
                for r in range(len(B)):
                    g_val = G[r] * inv_bw
                    M[r] = beta1 * M[r] + (1.0 - beta1) * g_val
                    V[r] = beta2 * V[r] + (1.0 - beta2) * (g_val * g_val)
                    m_hat = M[r] / bc1
                    v_hat = V[r] / bc2
                    B[r] = round(B[r] - eff_lr * m_hat / (math.sqrt(v_hat) + eps), 6)

        last_epoch_loss = ep_loss / max(ep_weight, 1e-9)

    params["trained_events"] = event_count
    params["trained_samples"] = len(samples)
    params["loss"] = round(last_epoch_loss, 5)
    params["updated"] = round(time.time(), 3)
    _save_neural_params(db, params)
    _RUNTIME_CACHE["sig"] = None
    return {
        "trained": True,
        "samples": len(samples),
        "events": event_count,
        "loss": params["loss"],
    }


def load_neural_params(db: sqlite3.Connection) -> dict[str, Any] | None:
    if not table_exists(db, "settings"):
        return None
    row = db.execute("select value from settings where k=?", (MODEL_SETTINGS_KEY,)).fetchone()
    if not row:
        return None
    try:
        data = json.loads(row[0])
        if (
            isinstance(data, dict)
            and data.get("version") == 1
            and isinstance(data.get("wp"), list)
            and len(data["wp"]) == LAT_DIM
            and len(data["wp"][0]) == IN_DIM
        ):
            return data
    except (ValueError, TypeError, IndexError, KeyError):
        return None
    return None


def _save_neural_params(db: sqlite3.Connection, params: dict[str, Any]) -> None:
    if not table_exists(db, "settings"):
        return
    db.execute(
        "insert or replace into settings(k, value) values(?, ?)",
        (MODEL_SETTINGS_KEY, json.dumps(params, separators=(",", ":"))),
    )


def neural_status(db: sqlite3.Connection) -> dict[str, Any]:
    params = load_neural_params(db)
    total_events = (
        int(
            db.execute(
                "select count(*) from events where action in ('more','like','repeat','finish','skip','less','dislike')"
            ).fetchone()[0]
            or 0
        )
        if table_exists(db, "events")
        else 0
    )
    if params is None:
        return {
            "ready": False,
            "trained_events": 0,
            "current_events": total_events,
            "trained_samples": 0,
            "loss": None,
            "updated": 0,
        }
    return {
        "ready": int(params.get("trained_samples", 0)) >= 3,
        "trained_events": int(params.get("trained_events", 0)),
        "current_events": total_events,
        "trained_samples": int(params.get("trained_samples", 0)),
        "loss": params.get("loss"),
        "updated": params.get("updated", 0),
    }


def maybe_online_update_neural(db: sqlite3.Connection, *, step_interval: int = 12) -> bool:
    """Incrementally fine-tune the sequence model every `step_interval` new rewarded events."""
    if not table_exists(db, "events") or not table_exists(db, "settings"):
        return False
    cur_events = int(
        db.execute(
            "select count(*) from events where action in ('more','like','repeat','finish','skip','less','dislike')"
        ).fetchone()[0]
        or 0
    )
    if cur_events < 4:
        return False
    params = load_neural_params(db)
    prev_events = int(params.get("trained_events", 0)) if params else 0
    if params is None or cur_events - prev_events >= max(4, step_interval):
        train_neural_seq(db, epochs=2 if params else 4, lr=0.012 if params else 0.018, max_samples=500)
        return True
    return False


def _recent_history_sequence(
    db: sqlite3.Connection,
    tail: list[int],
    context: list[tuple[int, float]],
    item_vecs: dict[int, list[float]],
    *,
    max_len: int = 14,
) -> list[tuple[int, float]]:
    """Assemble chronological sequence of (tid, gate) from DB `events` + live queue tail & session context."""
    steps: list[tuple[int, float]] = []

    if table_exists(db, "events"):
        rows = db.execute(
            """select tid, action, at from events
               where action in ('more','like','repeat','finish','play','skip','less','dislike')
               order by at desc, id desc limit 36"""
        ).fetchall()
        dedup_rev: list[tuple[int, float, float]] = []
        for r in reversed(rows):
            tid = int(r[0])
            if tid not in item_vecs:
                continue
            gate = ACTION_GATES.get(str(r[1] or ""))
            if gate is None:
                continue
            at = float(r[2] or 0.0)
            if dedup_rev and dedup_rev[-1][0] == tid and abs(at - dedup_rev[-1][2]) <= 600:
                if abs(gate) > abs(dedup_rev[-1][1]):
                    dedup_rev[-1] = (tid, gate, at)
                continue
            dedup_rev.append((tid, gate, at))
        steps.extend((tid, gate) for tid, gate, _ in dedup_rev[-max_len:])

    # Overlay recent queue tail (tracks played in current session not yet in events or newer)
    seen_recent = {tid for tid, _ in steps[-6:]}
    for raw_tid in (tail or [])[-6:]:
        tid = int(raw_tid)
        if tid in item_vecs and tid not in seen_recent:
            steps.append((tid, 0.55))
            seen_recent.add(tid)

    # Overlay explicit live session reactions (`context`: like=+1, boost=+1.25, skip=-0.35, dislike=-1)
    for raw_tid, weight in (context or [])[-8:]:
        tid = int(raw_tid)
        if tid not in item_vecs:
            continue
        gate = max(-1.1, min(1.3, float(weight)))
        if abs(gate) < 0.05:
            continue
        # Replace most recent occurrence of tid so live reaction overrides passive play
        replaced = False
        for idx in range(len(steps) - 1, max(-1, len(steps) - 8), -1):
            if steps[idx][0] == tid:
                steps[idx] = (tid, gate)
                replaced = True
                break
        if not replaced:
            steps.append((tid, gate))

    return steps[-max_len:]


def score_neural_sequence(
    db: sqlite3.Connection,
    tail: list[int],
    context: list[tuple[int, float]],
    *,
    now: float | None = None,
    auto_train: bool = False,
) -> dict[int, float]:
    """Compute sequential neural affinity scores in [0, 1] for evidenced tracks.

    Pure read-only by default (`auto_train=False`) so `engine.rank` never blocks on
    training or mutates the database during a ranking snapshot. Training runs on
    `/api/event` (`maybe_online_update_neural`) and `/api/neural/train`.
    """
    track_cnt = int(db.execute("select count(*) from tracks where not disliked and not reported").fetchone()[0] or 0)
    if track_cnt < 4:
        return {}

    params = load_neural_params(db)
    if params is None:
        if not auto_train:
            return {}
        train_neural_seq(db, epochs=3, max_samples=500, warm_start=False)
        params = load_neural_params(db)
        if params is None:
            return {}

    if int(params.get("trained_samples", 0)) < 3:
        return {}

    # Cache projected item vectors in memory when DB handle/path + model timestamp + track count match
    db_path_row = db.execute("pragma database_list").fetchone()
    db_file = str(db_path_row[2]) if db_path_row and len(db_path_row) > 2 else ""
    cache_sig = (db_file or f"mem:{id(db)}", params.get("updated"), track_cnt)

    if _RUNTIME_CACHE["sig"] == cache_sig:
        item_vecs = _RUNTIME_CACHE["item_vecs"]
        evidenced = _RUNTIME_CACHE["has_evidence"]
    else:
        inputs, evidenced = build_multimodal_inputs(db)
        item_vecs = {tid: _forward_item_fast(phi, params) for tid, phi in inputs.items()}
        _RUNTIME_CACHE["sig"] = cache_sig
        _RUNTIME_CACHE["item_vecs"] = item_vecs
        _RUNTIME_CACHE["has_evidence"] = evidenced
        _RUNTIME_CACHE["params"] = params

    seq_steps = _recent_history_sequence(db, tail, context, item_vecs)
    if len(seq_steps) < 2:
        return {}

    seq_h = [(item_vecs[tid], gate) for tid, gate in seq_steps if tid in item_vecs]
    if len(seq_h) < 2:
        return {}

    u_vec, _ = _forward_context(seq_h, _time_features(now), params)
    if math.hypot(*u_vec) <= 1e-9:
        return {}

    temp_eval = 2.4
    out: dict[int, float] = {}
    for tid in evidenced:
        h_vec = item_vecs.get(tid)
        if h_vec is not None:
            dot_val = math.sumprod(u_vec, h_vec)
            out[tid] = _clamp(0.5 + 0.5 * math.tanh(temp_eval * dot_val))
    return out
