"""Comprehensive unit tests for Muse RecSys v2 (`muse/recsys_v2.py` and `engine.py`)."""

from __future__ import annotations

import json
import random
import sqlite3
import time
import unittest
from datetime import datetime

import engine
from library import SCHEMA
from muse.recsys_v2 import (
    DEFAULT_CLAP_PRESETS,
    MOOD_AXES,
    ContextualBandit,
    PersonalizedPageRank,
    build_vibes,
    get_clap_presets,
    get_map_points,
    get_vibes,
    get_wave_map,
    ingest_feature_record,
    pack_f16,
    rebalance_queue,
    rename_vibe,
    score_preset_match,
    session_vibe_summary,
    unpack_f16,
    update_bandit,
)

ENRICH_DDL = """
create table if not exists track_tags(
    tid integer references tracks(id) on delete cascade,
    tag text not null,
    weight real not null,
    source text not null,
    primary key(tid, tag, source)
);
create index if not exists idx_track_tags_tag on track_tags(tag);
create table if not exists artist_links(
    seed_artist text not null,
    cand_artist text not null,
    strength real not null,
    source text not null,
    primary key(seed_artist, cand_artist, source)
);
create index if not exists idx_artist_links_cand on artist_links(cand_artist);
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
);
create table if not exists clusters(
    id integer primary key,
    name text not null,
    user_named integer default 0,
    tags text default '[]',
    mood text default '{}',
    centroid blob,
    updated real not null
);
create table if not exists enrich_state(
    tid integer primary key references tracks(id) on delete cascade,
    mbid_at real default 0,
    meta_at real default 0,
    links_at real default 0,
    audio_at real default 0
);
create table if not exists bandit_state(
    k text primary key,
    value text not null,
    updated real not null
);
"""


def _make_db(*, enriched: bool = True) -> sqlite3.Connection:
    db = sqlite3.connect(":memory:")
    db.executescript(SCHEMA)
    if enriched:
        db.executescript(ENRICH_DDL)
        db.execute("alter table tracks add column candidate integer default 0")
    return db


def _add_track(
    db: sqlite3.Connection,
    artist: str,
    title: str,
    *,
    meta: dict | None = None,
    origin: str = "import",
    liked: int = 0,
    disliked: int = 0,
    path: str = "files/a.mp3",
    candidate: int = 0,
    has_candidate_col: bool = True,
) -> int:
    key = f"{engine.norm(artist)}\n{engine.norm(title)}"
    raw_meta = json.dumps(meta or {})
    if has_candidate_col:
        cur = db.execute(
            "insert into tracks(artist,title,key,meta,origin,liked,disliked,path,candidate) values(?,?,?,?,?,?,?,?,?)",
            (artist, title, key, raw_meta, origin, liked, disliked, path, candidate),
        )
    else:
        cur = db.execute(
            "insert into tracks(artist,title,key,meta,origin,liked,disliked,path) values(?,?,?,?,?,?,?,?)",
            (artist, title, key, raw_meta, origin, liked, disliked, path),
        )
    return int(cur.lastrowid)


def _add_list(db: sqlite3.Connection, name: str, tids: list[int]) -> int:
    cur = db.execute("insert into lists(name) values(?)", (name,))
    pid = int(cur.lastrowid)
    db.executemany("insert or ignore into items(pid,tid) values(?,?)", [(pid, t) for t in tids])
    return pid


class TestRecSysV2(unittest.TestCase):
    def test_pack_unpack_f16(self):
        vec = [0.25, -0.5, 1.0, 0.0, 0.125]
        blob = pack_f16(vec)
        self.assertEqual(len(blob), len(vec) * 2)
        out = unpack_f16(blob, len(vec))
        self.assertEqual(len(out), len(vec))
        for a, b in zip(vec, out):
            self.assertAlmostEqual(a, b, places=3)

    def test_legacy_db_graceful_degradation(self):
        db = _make_db(enriched=False)
        t1 = _add_track(db, "Muse", "Uprising", meta={"genre": "rock"}, has_candidate_col=False)
        t2 = _add_track(db, "Muse", "Hysteria", meta={"genre": "rock"}, has_candidate_col=False)
        t3 = _add_track(db, "Other", "Calm", meta={"genre": "ambient"}, has_candidate_col=False)
        _add_list(db, "Rock", [t1, t2])
        cfg = engine.config({"explore": 0, "spacing": 0})
        rows, stats = engine.rank(db, cfg, False, set(), [], [], 10, engine.WEIGHTS)
        self.assertEqual(len(rows), 3)
        self.assertIsInstance(stats, dict)
        # Session summary, PPR, Bandit load, rebalance work without enriched tables
        self.assertTrue(session_vibe_summary(db, [(t1, 1.0)])["active"])
        self.assertTrue(PersonalizedPageRank(db).score({t1}))
        self.assertEqual(ContextualBandit.load(db).updates, 0)
        new_rows, _, vibe = rebalance_queue(db, cfg, False, set(), [], [(t1, 1.0)], [t2, t3], engine.WEIGHTS, offset=1)
        self.assertEqual(new_rows[0]["id"], t2)
        self.assertTrue(vibe["active"])
        db.close()

    def test_build_get_rename_vibes_and_preserve_user_named(self):
        db = _make_db(enriched=True)
        groups = [
            ("Power Metal", "Powerwolf", ["metal", "power metal"], {"energy": 0.9, "valence": 0.4}, [1, 0, 0, 0]),
            ("Symphonic", "Nightwish", ["symphonic", "metal"], {"energy": 0.8, "valence": 0.5}, [0.8, 0.6, 0, 0]),
            ("Post-Punk", "Кино", ["post-punk", "sad"], {"energy": 0.5, "valence": 0.2}, [0, 1, 0, 0]),
            ("Ambient Chill", "Tycho", ["ambient", "chill"], {"energy": 0.2, "valence": 0.6}, [0, 0, 1, 0]),
            ("Synthwave", "Carpenter Brut", ["synthwave", "electronic"], {"energy": 0.85, "valence": 0.55}, [0, 0, 0.3, 0.95]),
            ("Classic Jazz", "Miles Davis", ["jazz", "instrumental"], {"energy": 0.3, "valence": 0.7}, [0, 0, 0.7, -0.7]),
        ]
        all_lib = []
        now = time.time()
        for pl_name, artist, tags, mood, vec in groups:
            pl_tids = []
            for j in range(6):
                tid = _add_track(db, f"{artist} {j % 2}", f"{pl_name} Track {j}", meta=mood)
                pl_tids.append(tid)
                all_lib.append(tid)
                for tg in tags:
                    db.execute("insert into track_tags values(?,?,?,?)", (tid, tg, 0.9, "lastfm"))
                db.execute(
                    "insert into embeddings(tid,model,dim,vec,updated) values(?,?,?,?,?)",
                    (tid, "audio-v1", len(vec), pack_f16(vec), now),
                )
            _add_list(db, pl_name, pl_tids)

        # Giant generic Favorites playlist containing all tracks should NOT drown themed playlists
        _add_list(db, "My Favorites", all_lib)
        # Candidate track should NOT be counted inside cluster library tracks
        cand_tid = _add_track(db, "Powerwolf 0", "Discovery Song", candidate=1, meta={"energy": 0.9})

        vibes = build_vibes(db, force=True)
        self.assertGreaterEqual(len(vibes), 6)
        self.assertLessEqual(len(vibes), 14)

        all_assigned = [t for v in vibes for t in v["tracks"]]
        self.assertEqual(len(all_assigned), len(all_lib))
        self.assertNotIn(cand_tid, all_assigned)
        for v in vibes:
            self.assertIn("id", v)
            self.assertIn("name", v)
            self.assertIn("user_named", v)
            self.assertEqual(v["count"], len(v["tracks"]))
            self.assertIsInstance(v["tags"], list)
            self.assertIsInstance(v["mood"], dict)

        # Rename a vibe and confirm build_vibes(force=True) preserves user_named=1
        target_cid = vibes[0]["id"]
        renamed = rename_vibe(db, target_cid, "Мой Ночной Метал")
        self.assertEqual(renamed["name"], "Мой Ночной Метал")
        self.assertTrue(renamed["user_named"])

        rebuilt = build_vibes(db, force=True)
        preserved = [v for v in rebuilt if v["user_named"] and v["name"] == "Мой Ночной Метал"]
        self.assertEqual(len(preserved), 1)
        self.assertEqual(preserved[0]["id"], target_cid)

        # Invalid renames raise ValueError
        with self.assertRaises(ValueError):
            rename_vibe(db, target_cid, "   ")
        with self.assertRaises(ValueError):
            rename_vibe(db, 99999, "Nope")

        # get_vibes returns saved clusters
        fetched = get_vibes(db)
        self.assertEqual(len(fetched), len(rebuilt))
        db.close()

    def test_get_map_points_and_preserve_umap_coords(self):
        db = _make_db(enriched=True)
        now = time.time()
        tids = []
        for i in range(12):
            tid = _add_track(
                db,
                f"Artist {i % 3}",
                f"Song {i}",
                meta={"energy": 0.1 * (i % 9), "valence": 0.5, "genre": "rock" if i < 6 else "ambient"},
                liked=int(i == 0),
                path="" if i == 11 else "files/ok.mp3",
                candidate=int(i == 10),
            )
            tids.append(tid)
        # Put external UMAP coordinates on track 0
        db.execute(
            "insert into embeddings(tid,model,dim,map_x,map_y,updated) values(?,?,?,?,?,?)",
            (tids[0], "umap:essentia-v1", 0, 0.42, -0.77, now),
        )
        build_vibes(db, force=True)
        mp = get_map_points(db)
        self.assertIn("points", mp)
        self.assertIn("clusters", mp)
        self.assertEqual(len(mp["points"]), 12)
        by_id = {p["id"]: p for p in mp["points"]}
        # Preserved external umap: coords!
        self.assertAlmostEqual(by_id[tids[0]]["x"], 0.42, places=3)
        self.assertAlmostEqual(by_id[tids[0]]["y"], -0.77, places=3)
        self.assertTrue(by_id[tids[0]]["liked"])
        self.assertTrue(by_id[tids[10]]["candidate"])
        self.assertFalse(by_id[tids[11]]["playable"])
        for p in mp["points"]:
            self.assertGreaterEqual(p["x"], -1.0)
            self.assertLessEqual(p["x"], 1.0)
            self.assertGreaterEqual(p["y"], -1.0)
            self.assertLessEqual(p["y"], 1.0)
            for key in ("id", "artist", "title", "x", "y", "cluster_id", "liked", "playable", "energy", "valence", "candidate"):
                self.assertIn(key, p)
        for cl in mp["clusters"]:
            for key in ("id", "name", "count", "color_idx"):
                self.assertIn(key, cl)
        db.close()

    def test_session_vibe_summary_and_rocchio_steering(self):
        db = _make_db(enriched=True)
        m1 = _add_track(db, "Rammstein", "Du Hast", meta={"energy": 0.95, "valence": 0.35, "bpm": 125, "genre": "industrial, metal"})
        m2 = _add_track(db, "Powerwolf", "Army", meta={"energy": 0.92, "valence": 0.40, "bpm": 135, "genre": "metal, power metal"})
        m3 = _add_track(db, "Sabaton", "Primo", meta={"energy": 0.90, "valence": 0.45, "bpm": 130, "genre": "metal"})
        s1 = _add_track(db, "Cigarettes After Sex", "Apocalypse", meta={"energy": 0.15, "valence": 0.20, "bpm": 75, "genre": "ambient, sad"})
        s2 = _add_track(db, "Low", "Lullaby", meta={"energy": 0.12, "valence": 0.18, "bpm": 70, "genre": "slowcore, sad"})
        s3 = _add_track(db, "Beach House", "Space", meta={"energy": 0.20, "valence": 0.25, "bpm": 80, "genre": "ambient, sad"})

        # Empty context -> inactive
        empty = session_vibe_summary(db, [])
        self.assertFalse(empty["active"])
        self.assertEqual(empty["strength"], 0.0)
        self.assertEqual(empty["label"], "")

        # Strength ramps 0.20 -> 0.44 -> 0.68
        v1 = session_vibe_summary(db, [(m1, 1.0)])
        v2 = session_vibe_summary(db, [(m1, 1.0), (s1, -1.0)])
        v3 = session_vibe_summary(db, [(m1, 1.0), (s1, -1.0), (m2, 1.0)])
        self.assertTrue(v1["active"])
        self.assertAlmostEqual(v1["strength"], 0.20, places=2)
        self.assertAlmostEqual(v2["strength"], 0.44, places=2)
        self.assertAlmostEqual(v3["strength"], 0.68, places=2)
        self.assertTrue(v3["boost"])
        self.assertTrue(v3["avoid"])
        self.assertIn("Вайб:", v3["label"])

        # Ranking with contrastive session context puts metal (m3) above sad/ambient (s2, s3)
        cfg = engine.config({"explore": 0, "spacing": 0})
        rows, _ = engine.rank(db, cfg, False, {m1, m2, s1}, [], [(m1, 1.0), (s1, -1.0), (m2, 1.0)], 3, engine.WEIGHTS)
        self.assertEqual(rows[0]["id"], m3)
        self.assertGreater(rows[0]["features"]["session"], 0.6)
        self.assertLess(rows[-1]["features"]["session"], 0.45)
        db.close()

    def test_personalized_pagerank_multihop_and_speed(self):
        db = _make_db(enriched=True)
        seed = _add_track(db, "ArtistA", "Seed")
        via_pl = _add_track(db, "ArtistB", "PlaylistMate")
        via_rev_link = _add_track(db, "ArtistC", "ReverseLink")
        via_artist_link = _add_track(db, "ArtistD", "SimArtistTrack")
        via_tag = _add_track(db, "ArtistE", "SharedTagTrack")
        isolated = _add_track(db, "ArtistZ", "Unrelated")

        _add_list(db, "Themed", [seed, via_pl])
        # Reverse link (via_rev_link -> seed) must still propagate bidirectionally!
        db.execute("insert into links values(?,?,?)", (via_rev_link, seed, 0.9))
        db.execute("insert into artist_links values(?,?,?,?)", ("ArtistA", "ArtistD", 0.85, "lb"))
        db.execute("insert into track_tags values(?,?,?,?)", (seed, "shoegaze", 1.0, "lastfm"))
        db.execute("insert into track_tags values(?,?,?,?)", (via_tag, "shoegaze", 1.0, "lastfm"))

        t0 = time.perf_counter()
        ppr = PersonalizedPageRank(db)
        scores = ppr.score({seed})
        elapsed_ms = (time.perf_counter() - t0) * 1000.0

        self.assertLess(elapsed_ms, 50.0)
        for tid in (via_pl, via_rev_link, via_artist_link, via_tag):
            self.assertGreater(scores.get(tid, 0.0), 0.0, f"Expected PPR > 0 for track {tid}")
        self.assertEqual(scores.get(isolated, 0.0), 0.0)
        db.close()

    def test_contextual_bandit_sherman_morrison_and_persistence(self):
        db = _make_db(enriched=True)
        t_weekday = datetime(2026, 6, 3, 9, 0).timestamp()  # Wednesday 09:00
        t_weekend = datetime(2026, 6, 6, 22, 0).timestamp()  # Saturday 22:00

        # Explicit missingness: missing features are 0.0, time context differs
        x1 = ContextualBandit.featurize({"sound": 0.9}, now=t_weekday)
        x2 = ContextualBandit.featurize({"sound": 0.9}, now=t_weekend)
        self.assertAlmostEqual(x1[0], 0.4, places=5)
        self.assertEqual(x1[1], 0.0)  # missing `taste` is strictly neutral 0.0
        self.assertNotEqual(x1[-3:], x2[-3:])

        b0 = ContextualBandit.load(db)
        init_unc = b0.summary()["uncertainty"]
        init_sound = b0.summary()["weights"]["sound"]
        init_mood = b0.summary()["weights"]["mood"]

        # Positive reward when `sound` is high, negative when `mood` is high
        for _ in range(8):
            update_bandit(db, {"sound": 0.95, "graph": 0.9}, 1.0, now=t_weekday)
            update_bandit(db, {"mood": 0.95}, 0.0, now=t_weekday)

        loaded = ContextualBandit.load(db)
        summary = loaded.summary()
        self.assertEqual(loaded.updates, 16)
        self.assertLess(summary["uncertainty"], init_unc)
        self.assertGreater(summary["weights"]["sound"], init_sound)
        self.assertLess(summary["weights"]["mood"], init_mood)

        # Deterministic at beta=0, stochastic at beta>0
        self.assertEqual(loaded.sample_theta(beta=0.0), loaded.mu)
        s_a = loaded.sample_theta(beta=0.5, rng=random.Random(1))
        s_b = loaded.sample_theta(beta=0.5, rng=random.Random(2))
        self.assertNotEqual(s_a, s_b)
        # Re-exported from engine
        self.assertIs(engine.update_bandit, update_bandit)
        db.close()

    def test_mood_bugfix_and_denominator_bias_fix(self):
        # 1. mood=0.35 bugfix: tracks missing mood attrs do NOT get mood=0.35
        db = _make_db(enriched=True)
        t_with = _add_track(db, "A", "HasMood", meta={"energy": 0.8})
        t_miss = _add_track(db, "B", "NoMood", meta={})
        cfg = engine.config({"energy": 0.8, "valence": 0.5, "explore": 0, "spacing": 0})
        rows, _ = engine.rank(db, cfg, False, set(), [], [], 10, engine.WEIGHTS)
        by_id = {r["id"]: r for r in rows}
        self.assertIn("mood", by_id[t_with]["features"])
        self.assertAlmostEqual(by_id[t_with]["features"]["mood"], 1.0, places=4)
        self.assertNotIn("mood", by_id[t_miss]["features"])

        # 2. Denominator bias fix: corroborating positive signals strictly beat a single signal
        w = engine.WEIGHTS
        single = engine.weighted({"related": 0.9}, w)
        rich = engine.weighted({"related": 0.9, "taste": 0.85, "sound": 0.85, "lists": 0.85}, w)
        self.assertGreater(rich, single)
        self.assertAlmostEqual(engine.weighted({}, w), 0.5, places=5)
        db.close()

    def test_config_vibe_source_and_rebalance_offset(self):
        c = engine.config({"source": "vibe", "seed": "2", "rebalanceOffset": 99})
        self.assertEqual(c["source"], "vibe")
        self.assertEqual(c["rebalanceOffset"], 10)
        c2 = engine.config({"rebalanceOffset": -5})
        self.assertEqual(c2["rebalanceOffset"], 0)

        db = _make_db(enriched=True)
        for i in range(12):
            _add_track(db, f"Band {i % 3}", f"Track {i}", meta={"genre": "rock" if i < 6 else "jazz"})
        vibes = build_vibes(db, force=True)
        rows, _ = engine.rank(
            db,
            engine.config({"source": "vibe", "seed": str(vibes[0]["id"]), "explore": 0, "spacing": 0}),
            False,
            set(),
            [],
            [],
            10,
            engine.WEIGHTS,
        )
        self.assertTrue(len(rows) > 0)
        with self.assertRaises(ValueError):
            engine.rank(
                db,
                engine.config({"source": "vibe", "seed": "9999"}),
                False,
                set(),
                [],
                [],
                10,
                engine.WEIGHTS,
            )
        db.close()

    def test_rebalance_queue_offset_and_mmr_smooth_transitions(self):
        db = _make_db(enriched=True)
        seed = _add_track(db, "Heavy", "Seed", meta={"energy": 0.9, "bpm": 140, "genre": "metal"})
        locked1 = _add_track(db, "Locked1", "Keep1", meta={"energy": 0.85, "bpm": 136, "genre": "metal"})
        locked2 = _add_track(db, "Locked2", "Keep2", meta={"energy": 0.88, "bpm": 138, "genre": "metal"})
        smooth = _add_track(db, "MetalNext", "Smooth", meta={"energy": 0.86, "bpm": 135, "genre": "metal"})
        jarring = _add_track(db, "MetalJarring", "Jarring", meta={"energy": 0.10, "bpm": 60, "genre": "metal"})
        chill = _add_track(db, "ChillOut", "Slow", meta={"energy": 0.15, "bpm": 70, "genre": "ambient"})
        for k in range(6):
            _add_track(db, f"Extra{k}", f"Song{k}", meta={"energy": 0.5, "bpm": 110, "genre": "pop"})

        cfg = engine.config({"explore": 0, "spacing": 1})
        new_rows, stats, vibe = rebalance_queue(
            db,
            cfg,
            False,
            {seed},
            [seed],
            [(seed, 1.0), (chill, -1.0)],
            [locked1, locked2, chill, jarring],
            engine.WEIGHTS,
            offset=2,
        )
        self.assertTrue(vibe["active"])
        self.assertEqual([r["id"] for r in new_rows[:2]], [locked1, locked2])
        tail_ids = [r["id"] for r in new_rows[2:]]
        self.assertNotIn(locked1, tail_ids)
        self.assertNotIn(locked2, tail_ids)
        # Smooth metal candidate beats jarring/chill candidates right after locked2
        self.assertLess(tail_ids.index(smooth), tail_ids.index(chill))
        self.assertLess(tail_ids.index(smooth), tail_ids.index(jarring))
        db.close()

    def test_multi_interest_no_20_track_truncation(self):
        db = _make_db(enriched=True)
        # 25 recent jazz tracks + 10 older metal tracks in user library (35 total > 20)
        metal_tids = []
        for i in range(10):
            t = _add_track(db, f"MetalBand{i % 2}", f"M{i}", meta={"genre": "metal", "vector": [1, 0, 0], "model": "v1"})
            metal_tids.append(t)
        _add_list(db, "Metal Mix", metal_tids)

        jazz_tids = []
        for i in range(25):
            t = _add_track(db, f"JazzBand{i % 3}", f"J{i}", liked=1, meta={"genre": "jazz", "vector": [0, 1, 0], "model": "v1"})
            jazz_tids.append(t)
        _add_list(db, "Jazz Mix", jazz_tids)

        # Fresh candidate matching older metal cluster vs unrelated ambient candidate
        cand_metal = _add_track(db, "NewMetal", "FreshMetal", candidate=1, meta={"genre": "metal", "vector": [0.98, 0.02, 0], "model": "v1"})
        cand_other = _add_track(db, "NewOther", "FreshOther", candidate=1, meta={"genre": "folk", "vector": [0, 0, 1], "model": "v1"})

        cfg = engine.config({"source": "all", "novelty": 1.0, "explore": 0, "spacing": 0})
        rows, _ = engine.rank(db, cfg, False, set(), [], [], 10, engine.WEIGHTS)
        ids = [r["id"] for r in rows]
        self.assertEqual(ids[0], cand_metal)
        self.assertGreater(rows[0]["score"], next(r["score"] for r in rows if r["id"] == cand_other))
        db.close()

    def test_mood_axes_and_reexports(self):
        self.assertEqual(
            MOOD_AXES,
            ("aggressive", "sad", "happy", "relaxed", "energy", "valence", "bpm_norm"),
        )
        self.assertEqual(len(DEFAULT_CLAP_PRESETS), 8)
        self.assertIs(engine.MOOD_AXES, MOOD_AXES)
        self.assertIs(engine.get_clap_presets, get_clap_presets)
        self.assertIs(engine.ingest_feature_record, ingest_feature_record)

    def test_ingest_feature_record_track_and_clap_presets(self):
        db = _make_db(enriched=True)
        existing_tid = _add_track(
            db,
            "Powerwolf",
            "Army of the Night",
            meta={"mbid": "mbid-123", "album": "Blessed & Possessed", "duration": 201},
            liked=1,
        )
        pid = _add_list(db, "Metal", [existing_tid])

        # 1. Ingest v2 track record by tid — must preserve mbid/album/duration/liked/playlists
        tid, kind = ingest_feature_record(
            db,
            {
                "tid": existing_tid,
                "model": "clap+effnet",
                "vector": [0.8, 0.2, 0.0, 0.0],
                "mood_vec": [0.92, 0.05, 0.15, 0.04, 0.91, 0.42, 0.78],
                "energy": 0.91,
                "valence": 0.42,
                "bpm": 170,
                "vocals": "Мужской",
                "genre": "power metal, heavy metal",
                "tags": [{"tag": "power metal", "weight": 0.95}, {"tag": "epic", "weight": 0.7}],
                "map_x": 0.33,
                "map_y": -0.66,
                "cluster_id": 3,
                "map_model": "umap:clap+effnet",
            },
        )
        self.assertEqual((tid, kind), (existing_tid, "track"))

        # Check preserved track fields + merged meta
        row = db.execute("select liked, meta from tracks where id=?", (existing_tid,)).fetchone()
        self.assertEqual(row[0], 1)
        meta = json.loads(row[1])
        self.assertEqual(meta["mbid"], "mbid-123")
        self.assertEqual(meta["album"], "Blessed & Possessed")
        self.assertEqual(meta["duration"], 201)
        self.assertEqual(meta["bpm"], 170)
        self.assertEqual(meta["vocals"], "Мужской")
        self.assertAlmostEqual(meta["energy"], 0.91, places=3)
        self.assertEqual(db.execute("select count(*) from items where pid=? and tid=?", (pid, existing_tid)).fetchone()[0], 1)

        # Check embeddings (float16 vec, 7-axis mood_vec, umap: model)
        emb = db.execute(
            "select model, dim, vec, mood_vec, map_x, map_y, cluster_id from embeddings where tid=?",
            (existing_tid,),
        ).fetchone()
        self.assertEqual(emb[0], "umap:clap+effnet")
        self.assertEqual(emb[1], 4)
        self.assertEqual(len(unpack_f16(emb[2], emb[1])), 4)
        mv = unpack_f16(emb[3])
        self.assertEqual(len(mv), 7)
        self.assertAlmostEqual(mv[0], 0.92, places=2)
        self.assertAlmostEqual(emb[4], 0.33, places=3)
        self.assertAlmostEqual(emb[5], -0.66, places=3)
        self.assertEqual(emb[6], 3)

        # Check track_tags & enrich_state.audio_at
        tags = dict(db.execute("select tag, weight from track_tags where tid=?", (existing_tid,)).fetchall())
        self.assertAlmostEqual(tags["power metal"], 0.95, places=3)
        audio_at = db.execute("select audio_at from enrich_state where tid=?", (existing_tid,)).fetchone()[0]
        self.assertGreater(audio_at, 0)

        # External UMAP coords survive build_vibes(force=True)
        build_vibes(db, force=True)
        mp = get_map_points(db)
        pt = next(p for p in mp["points"] if p["id"] == existing_tid)
        self.assertAlmostEqual(pt["x"], 0.33, places=3)
        self.assertAlmostEqual(pt["y"], -0.66, places=3)

        # 2. Upsert brand-new track by (artist, title) with origin='features'
        new_tid, kind2 = ingest_feature_record(
            db,
            {
                "artist": "Tycho",
                "title": "Awake",
                "model": "clap+effnet",
                "vector": [0.0, 0.0, 0.95, 0.3],
                "mood_vec": [0.05, 0.25, 0.45, 0.92, 0.22, 0.62, 0.35],
            },
        )
        self.assertIsNotNone(new_tid)
        self.assertEqual(kind2, "track")
        self.assertEqual(db.execute("select origin from tracks where id=?", (new_tid,)).fetchone()[0], "features")

        # 3. CLAP presets header line
        before_presets = get_clap_presets(db)
        self.assertEqual(len(before_presets), 8)
        self.assertTrue(all(not p["has_vector"] for p in before_presets))

        none_tid, kind3 = ingest_feature_record(
            db,
            {
                "type": "clap_presets",
                "model": "laion/larger_clap_music_and_speech",
                "presets": [
                    {
                        "id": "aggressive_metal",
                        "name": "Агрессивный метал",
                        "prompt": "aggressive heavy metal",
                        "vector": [1.0, 0.0, 0.0, 0.0],
                    },
                    {
                        "id": "night_chill",
                        "name": "Ночной чилл",
                        "prompt": "night chill ambient",
                        "vector": [0.0, 0.0, 1.0, 0.0],
                    },
                ],
            },
        )
        self.assertIsNone(none_tid)
        self.assertEqual(kind3, "clap_presets")

        after_presets = get_clap_presets(db)
        by_pid = {p["id"]: p for p in after_presets}
        self.assertTrue(by_pid["aggressive_metal"]["has_vector"])
        self.assertTrue(by_pid["night_chill"]["has_vector"])
        self.assertFalse(by_pid["sad_ballad"]["has_vector"])
        # Raw vectors must NEVER leak to the browser payload
        for p in after_presets:
            self.assertNotIn("vector", p)

        # Invalid record raises ValueError
        with self.assertRaises(ValueError):
            ingest_feature_record(db, {"only_garbage": True})
        db.close()

    def test_clap_presets_source_and_custom_preset_vector(self):
        db = _make_db(enriched=True)
        t_metal = _add_track(db, "BandM", "Rage")
        t_sad = _add_track(db, "BandS", "Tears")
        t_chill = _add_track(db, "BandC", "Breeze")

        # Stage 1: Fallback mode (ONLY mood_vec, NO CLAP vectors yet!)
        ingest_feature_record(
            db,
            {
                "tid": t_metal,
                "model": "dsp",
                "mood_vec": [0.95, 0.05, 0.2, 0.05, 0.92, 0.4, 0.85],
            },
        )
        ingest_feature_record(
            db,
            {
                "tid": t_sad,
                "model": "dsp",
                "mood_vec": [0.05, 0.95, 0.1, 0.6, 0.2, 0.15, 0.25],
            },
        )
        ingest_feature_record(
            db,
            {
                "tid": t_chill,
                "model": "dsp",
                "mood_vec": [0.05, 0.2, 0.4, 0.95, 0.18, 0.6, 0.3],
            },
        )

        # Fallback preset ranking without CLAP vectors
        r_metal, _ = engine.rank(
            db,
            engine.config({"source": "preset", "seed": "aggressive_metal", "explore": 0, "spacing": 0}),
            False,
            set(),
            [],
            [],
            3,
            engine.WEIGHTS,
        )
        self.assertEqual(r_metal[0]["id"], t_metal)

        r_sad, _ = engine.rank(
            db,
            engine.config({"source": "preset", "seed": "sad_ballad", "explore": 0, "spacing": 0}),
            False,
            set(),
            [],
            [],
            3,
            engine.WEIGHTS,
        )
        self.assertEqual(r_sad[0]["id"], t_sad)

        r_chill, _ = engine.rank(
            db,
            engine.config({"source": "preset", "seed": "night_chill", "explore": 0, "spacing": 0}),
            False,
            set(),
            [],
            [],
            3,
            engine.WEIGHTS,
        )
        self.assertEqual(r_chill[0]["id"], t_chill)

        # Stage 2: CLAP vector mode (even with umap: prefix on track model!)
        ingest_feature_record(
            db,
            {"tid": t_metal, "model": "clap", "map_model": "umap:clap", "vector": [1.0, 0.0, 0.0]},
        )
        ingest_feature_record(
            db,
            {"tid": t_sad, "model": "clap", "map_model": "umap:clap", "vector": [0.0, 1.0, 0.0]},
        )
        ingest_feature_record(
            db,
            {"tid": t_chill, "model": "clap", "map_model": "umap:clap", "vector": [0.0, 0.0, 1.0]},
        )
        ingest_feature_record(
            db,
            {
                "type": "clap_presets",
                "model": "laion/clap",
                "presets": [
                    {"id": "night_chill", "vector": [0.0, 0.0, 1.0]},
                ],
            },
        )
        scores = score_preset_match(db, "night_chill")
        self.assertGreater(scores[t_chill], scores[t_metal])

        # Stage 3: Custom free-text preset_vector in rank() & rebalance_queue()
        r_custom, _ = engine.rank(
            db,
            engine.config({"source": "preset", "seed": "", "explore": 0, "spacing": 0}),
            False,
            set(),
            [],
            [],
            3,
            engine.WEIGHTS,
            preset_vector=[0.0, 1.0, 0.0],
        )
        self.assertEqual(r_custom[0]["id"], t_sad)

        reb_rows, _, _ = rebalance_queue(
            db,
            engine.config({"source": "preset", "seed": "", "explore": 0, "spacing": 0}),
            False,
            set(),
            [],
            [],
            [t_metal, t_chill],
            engine.WEIGHTS,
            offset=0,
            preset_vector=[0.0, 0.0, 1.0],
        )
        self.assertEqual(reb_rows[0]["id"], t_chill)

        # Invalid preset ID raises ValueError
        with self.assertRaises(ValueError):
            engine.rank(
                db,
                engine.config({"source": "preset", "seed": "nonexistent_preset"}),
                False,
                set(),
                [],
                [],
                3,
                engine.WEIGHTS,
            )
        db.close()

    def test_7axis_mood_vec_rocchio_steering_aggressive_vs_sad(self):
        """Rocchio u+ - u- operates directly on 7-axis embeddings.mood_vec with zero tags/artist overlap."""
        db = _make_db(enriched=True)
        # No genre, no tags, distinct artists — ONLY embeddings.mood_vec + embeddings.vec distinguish them!
        pos_seed = _add_track(db, "Alpha", "Track 1")
        neg_seed = _add_track(db, "Beta", "Track 2")
        cand_agg = _add_track(db, "Gamma", "Track 3")
        cand_sad = _add_track(db, "Delta", "Track 4")

        for tid, mvec, evec in (
            (pos_seed, [0.95, 0.05, 0.2, 0.05, 0.92, 0.4, 0.85], [0.98, 0.1, 0.0]),
            (neg_seed, [0.05, 0.95, 0.1, 0.75, 0.15, 0.18, 0.2], [0.05, 0.99, 0.0]),
            (cand_agg, [0.90, 0.08, 0.2, 0.08, 0.88, 0.42, 0.82], [0.95, 0.15, 0.0]),
            (cand_sad, [0.08, 0.92, 0.1, 0.72, 0.18, 0.20, 0.22], [0.08, 0.96, 0.0]),
        ):
            ingest_feature_record(
                db,
                {
                    "tid": tid,
                    "model": "clap+effnet",
                    "map_model": "umap:clap+effnet",
                    "vector": evec,
                    "mood_vec": mvec,
                },
            )

        ctx = [(pos_seed, 1.0), (neg_seed, -1.0)]
        vibe = session_vibe_summary(db, ctx)
        self.assertTrue(vibe["active"])
        self.assertIn("Агрессивнее", vibe["boost"])
        self.assertIn("Грустное", vibe["avoid"])
        self.assertIn("Агрессивнее ↑", vibe["label"])
        self.assertIn("Грустное ↓", vibe["label"])

        cfg = engine.config({"explore": 0, "spacing": 0})
        rows, _ = engine.rank(db, cfg, False, {pos_seed, neg_seed}, [], ctx, 2, engine.WEIGHTS)
        self.assertEqual([r["id"] for r in rows], [cand_agg, cand_sad])
        self.assertGreater(rows[0]["features"]["session"], 0.65)
        self.assertLess(rows[1]["features"]["session"], 0.40)
        db.close()

    def test_get_wave_map_pinned_collision_free_modes_and_artist_limit(self):
        db = _make_db(enriched=True)
        now = time.time()
        old_ts = now - 90 * 86400
        genres = ["metal", "synthwave", "post-punk", "ambient", "indie pop", "jazz"]
        tids = []
        # 54 tracks across 18 artists (3 tracks each) + 6 tracks for one prolific artist
        for idx in range(54):
            g = genres[idx % len(genres)]
            artist = f"Artist_{idx // 3}"
            tid = _add_track(
                db,
                artist,
                f"Song_{idx}",
                meta={
                    "genre": g,
                    "energy": round(0.15 + 0.14 * (idx % 6), 2),
                    "valence": round(0.2 + 0.12 * (idx % 5), 2),
                },
                liked=int(idx % 3 == 0),
                candidate=int(idx >= 30),
            )
            if idx % 3 == 0:
                db.execute("update tracks set last=? where id=?", (old_ts, tid))
            tids.append(tid)

        # Add 6 tracks by "SameArtist" so we can test artist_limit=2 on free vs pinned
        same_tids = []
        for j in range(6):
            tid = _add_track(
                db,
                "SameArtist",
                f"Track_{j}",
                meta={"genre": "metal", "energy": 0.9, "valence": 0.4},
                liked=1,
            )
            db.execute("update tracks set last=? where id=?", (old_ts, tid))
            same_tids.append(tid)

        build_vibes(db, force=True)

        # Pin 3 tracks of "SameArtist" (exceeding artist_limit=2!) at exact coordinates
        # plus check out-of-bounds clamping on one pinned node
        pinned_in = [
            {"id": same_tids[0], "x": 700.0, "y": 340.0},
            {"id": same_tids[1], "x": 520.5, "y": 210.5},
            {"id": same_tids[2], "x": 880.0, "y": 460.0},
        ]

        # Test all 4 modes: mix, new, forgotten, venture
        for mode in ("mix", "new", "forgotten", "venture"):
            mode_defaults = engine.MODES[mode]
            cfg = engine.config({"mode": mode, **mode_defaults})
            res = get_wave_map(
                db,
                cfg,
                False,
                set(),
                [],
                [(same_tids[0], 1.0)],
                engine.WEIGHTS,
                current_id=same_tids[0],
                pinned=pinned_in,
                artist_limit=2,
                limit=34,
                now=now,
            )
            self.assertEqual(res["mode"], mode)
            self.assertTrue(res["vibe"]["active"])
            self.assertIsInstance(res["stats"], dict)
            self.assertTrue(len(res["regions"]) >= 1)

            nodes = res["nodes"]
            # Pinned nodes preserved in exact order with exact coordinates and pinned=True
            pinned_out = [n for n in nodes if n["pinned"]]
            self.assertEqual([n["id"] for n in pinned_out], [p["id"] for p in pinned_in])
            for p_in, p_out in zip(pinned_in, pinned_out):
                self.assertEqual(p_out["x"], p_in["x"])
                self.assertEqual(p_out["y"], p_in["y"])

            # No duplicate IDs across pinned and free nodes
            all_ids = [n["id"] for n in nodes]
            self.assertEqual(len(all_ids), len(set(all_ids)))

            # artist_limit=2 enforced on FREE nodes only (pinned 3 tracks of SameArtist all survived!)
            free_nodes = [n for n in nodes if not n["pinned"]]
            if free_nodes:
                ph = ",".join("?" * len(free_nodes))
                artists_map = dict(
                    db.execute(
                        f"select id, artist from tracks where id in ({ph})",
                        tuple(n["id"] for n in free_nodes),
                    )
                )
                free_counts: dict[str, int] = {}
                for fn in free_nodes:
                    a = engine.norm(artists_map[fn["id"]])
                    free_counts[a] = free_counts.get(a, 0) + 1
                    self.assertLessEqual(free_counts[a], 2, f"artist_limit violated for {a} in mode={mode}")

            # Every node strictly inside [80, 1320] x [70, 610] and collision-free (>= 100px)
            for n in nodes:
                self.assertGreaterEqual(n["x"], 80.0)
                self.assertLessEqual(n["x"], 1320.0)
                self.assertGreaterEqual(n["y"], 70.0)
                self.assertLessEqual(n["y"], 610.0)
                for key in ("id", "x", "y", "pinned", "cluster_id", "region", "why"):
                    self.assertIn(key, n)

            for i in range(len(nodes)):
                for j in range(i + 1, len(nodes)):
                    if nodes[i]["pinned"] and nodes[j]["pinned"]:
                        continue
                    dist = ((nodes[i]["x"] - nodes[j]["x"]) ** 2 + (nodes[i]["y"] - nodes[j]["y"]) ** 2) ** 0.5
                    self.assertGreaterEqual(dist, 100.0, f"Overlap ({dist:.1f}px) in mode={mode}")

            # Full map (`mix`) should have 4..7 region labels
            if mode == "mix":
                self.assertEqual(len(nodes), 34)
                self.assertGreaterEqual(len(res["regions"]), 4)
                self.assertLessEqual(len(res["regions"]), 7)
                for reg in res["regions"]:
                    for key in ("name", "x", "y", "cluster_id"):
                        self.assertIn(key, reg)

        # Refreshing the same mode with exclude refreshes free nodes while keeping pinned fixed
        cfg_mix = engine.config({"mode": "mix", **engine.MODES["mix"]})
        r1 = get_wave_map(
            db, cfg_mix, False, set(), [], [], engine.WEIGHTS, pinned=pinned_in, limit=20, now=now
        )
        free1 = {n["id"] for n in r1["nodes"] if not n["pinned"]}
        r2 = get_wave_map(
            db, cfg_mix, False, free1, [], [], engine.WEIGHTS, pinned=pinned_in, limit=20, now=now
        )
        free2 = {n["id"] for n in r2["nodes"] if not n["pinned"]}
        self.assertTrue(free1.isdisjoint(free2))
        self.assertEqual(
            [(n["id"], n["x"], n["y"]) for n in r2["nodes"] if n["pinned"]],
            [(p["id"], p["x"], p["y"]) for p in pinned_in],
        )
        db.close()

    def test_get_wave_map_graceful_without_embeddings(self):
        """Legacy DB with no embeddings/clusters/track_tags still produces a clean, collision-free wave map."""
        db = _make_db(enriched=False)
        tids = [
            _add_track(
                db,
                f"Band{i}",
                f"Track{i}",
                meta={"genre": "rock" if i % 2 == 0 else "jazz"},
                has_candidate_col=False,
            )
            for i in range(18)
        ]
        cfg = engine.config({"mode": "mix", "explore": 0})
        res = get_wave_map(
            db,
            cfg,
            False,
            set(),
            [],
            [],
            engine.WEIGHTS,
            current_id=tids[0],
            limit=18,
        )
        self.assertEqual(len(res["nodes"]), 18)
        self.assertTrue(res["nodes"][0]["pinned"])
        self.assertEqual(res["nodes"][0]["id"], tids[0])
        self.assertTrue(len(res["regions"]) >= 1)
        for i in range(len(res["nodes"])):
            for j in range(i + 1, len(res["nodes"])):
                a, b = res["nodes"][i], res["nodes"][j]
                d = ((a["x"] - b["x"]) ** 2 + (a["y"] - b["y"]) ** 2) ** 0.5
                self.assertGreaterEqual(d, 100.0)
        db.close()

    def test_discover_excludes_already_heard_and_demotes_recent_tail(self):
        """In mode='new' (Discover), tracks with last>0 (even plays=0, fraction=0.1) or skipped>0
        are never returned again; in mix/venture, recently played and tail tracks are softly demoted."""
        db = _make_db(enriched=True)
        now = time.time()
        t_partial = _add_track(db, "Artist1", "Played15s")
        t_skipped = _add_track(db, "Artist2", "SkippedEarly")
        t_frac = _add_track(db, "Artist3", "SmallFraction")
        t_fresh1 = _add_track(db, "Artist4", "TrulyNew1")
        t_fresh2 = _add_track(db, "Artist5", "TrulyNew2")

        # Partial listen (15s, plays=0, fraction=0.10 < familiar=0.5)
        db.execute("update tracks set last=?, plays=0, fraction=0.10 where id=?", (now - 120, t_partial))
        # Skipped track even with cooldown=0 (old skip)
        db.execute("update tracks set skipped=?, plays=0, fraction=0.05 where id=?", (now - 10 * 86400, t_skipped))
        # Non-trivial fraction without plays
        db.execute("update tracks set fraction=0.08, plays=0 where id=?", (t_frac,))

        # Discover (mode='new', novelty=1) MUST exclude all three heard tracks
        cfg_new = engine.config({"mode": "new", "novelty": 1, "explore": 0, "spacing": 0, "cooldown": 0})
        rows, _ = engine.rank(db, cfg_new, False, set(), [], [], 10, engine.WEIGHTS, now=now)
        returned_ids = {r["id"] for r in rows}
        self.assertEqual(returned_ids, {t_fresh1, t_fresh2})
        self.assertNotIn(t_partial, returned_ids)
        self.assertNotIn(t_skipped, returned_ids)
        self.assertNotIn(t_frac, returned_ids)

        # In mix mode, recently played track and track in tail are demoted below fresh unplayed tracks
        cfg_mix = engine.config({"mode": "mix", "explore": 0, "spacing": 0})
        rows_mix, _ = engine.rank(db, cfg_mix, False, set(), [t_fresh2], [], 10, engine.WEIGHTS, now=now)
        mix_ids = [r["id"] for r in rows_mix]
        self.assertLess(mix_ids.index(t_fresh1), mix_ids.index(t_partial))
        self.assertLess(mix_ids.index(t_fresh1), mix_ids.index(t_fresh2))
        db.close()


if __name__ == "__main__":
    unittest.main()
