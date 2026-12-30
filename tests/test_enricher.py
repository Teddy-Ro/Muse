import ast
import json
import os
import sqlite3
import threading
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import MagicMock, patch

import requests

from library import SCHEMA, clean_artist, clean_title, related, upsert
from muse.enricher import (
    ENRICH_SCHEMA,
    enrich_once,
    enrich_status,
    ensure_schema,
    process_enrichment,
)
from muse.matching import (
    Hit,
    Recording,
    YtDlpAsset,
    _compatible_version,
    _version_tokens,
    choose,
)


def _memory_db() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute("pragma foreign_keys=on")
    con.executescript(SCHEMA)
    return con


class _FakeResponse:
    def __init__(self, payload, status_code=200, headers=None):
        self._payload = payload
        self.status_code = status_code
        self.headers = headers or {}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


class TestSchemaAndStatus(unittest.TestCase):
    def test_ensure_schema_is_idempotent_and_creates_all_tables(self):
        db = _memory_db()
        self.addCleanup(db.close)
        ensure_schema(db)
        # Running twice must be completely idempotent
        ensure_schema(db)

        tables = {
            row[0]
            for row in db.execute("select name from sqlite_master where type='table'")
        }
        for expected in (
            "track_tags",
            "artist_links",
            "embeddings",
            "clusters",
            "enrich_state",
            "bandit_state",
        ):
            self.assertIn(expected, tables)

        indexes = {
            row[0]
            for row in db.execute("select name from sqlite_master where type='index'")
        }
        self.assertIn("idx_track_tags_tag", indexes)
        self.assertIn("idx_artist_links_cand", indexes)

        cols = {row[1] for row in db.execute("pragma table_info(tracks)")}
        self.assertIn("candidate", cols)
        self.assertIn("track_tags", ENRICH_SCHEMA)

    def test_enrich_status_counts(self):
        db = _memory_db()
        self.addCleanup(db.close)
        ensure_schema(db)
        t1 = upsert(db, {"artist": "Muse", "title": "Blockades"}, "import")
        t2 = upsert(db, {"artist": "Muse", "title": "Hysteria", "mbid": "mbid-2"}, "import")
        db.execute(
            "insert into tracks(artist,title,key,meta,origin,candidate) values(?,?,?,?,?,?)",
            ("Radiohead", "Creep", "radiohead\ncreep", json.dumps({"mbid": "mbid-c"}), "discovery", 1),
        )
        db.execute("insert into track_tags values(?,?,?,?)", (t2, "rock", 0.9, "listenbrainz"))
        db.execute("insert into links values(?,?,?)", (t2, t1, 0.8))
        db.execute(
            "insert into embeddings(tid,model,dim,updated) values(?,?,?,?)",
            (t1, "test", 8, 1.0),
        )
        db.commit()

        st = enrich_status(db)
        self.assertEqual(
            st,
            {
                "total": 3,
                "library": 2,
                "candidates": 1,
                "with_mbid": 2,
                "with_tags": 1,
                "with_links": 1,
                "with_embeddings": 1,
                "pending_mbid": 1,
                "pending_meta": 2,
                "pending_links": 2,
            },
        )


class TestEnrichOnce(unittest.TestCase):
    def setUp(self):
        self.db = _memory_db()
        self.addCleanup(self.db.close)
        ensure_schema(self.db)
        self._sleep_patch = patch("muse.enricher._sleep")
        self._sleep_patch.start()
        self.addCleanup(self._sleep_patch.stop)
        self._env_patch = patch.dict(os.environ, {"LISTENBRAINZ_TOKEN": ""}, clear=False)
        self._env_patch.start()
        self.addCleanup(self._env_patch.stop)

    def test_no_permissions_makes_no_http_calls(self):
        upsert(self.db, {"artist": "Muse", "title": "Blockades"}, "import")
        with (
            patch("muse.enricher.requests.get") as mock_get,
            patch("muse.enricher.requests.post") as mock_post,
        ):
            res = enrich_once(self.db, permissions={})
        mock_get.assert_not_called()
        mock_post.assert_not_called()
        self.assertFalse(res["worked"])
        self.assertEqual(res["mbid"], 0)

    def test_enrichment_permission_flag_enables_listenbrainz(self):
        t1 = upsert(self.db, {"artist": "Muse", "title": "Uprising"}, "import")
        self.db.commit()

        def fake_get(url, params=None, headers=None, timeout=None, allow_redirects=False):
            if url.endswith("/recording-search/json"):
                return _FakeResponse(
                    [
                        {
                            "recording_mbid": "mbid-uprising",
                            "artist_credit_name": "Muse",
                            "recording_name": "Uprising",
                            "release_name": "The Resistance",
                            "artist_credit_mbids": ["ambid-muse"],
                        }
                    ]
                )
            if url.endswith("/metadata/recording/"):
                return _FakeResponse(
                    {
                        "mbid-uprising": {
                            "release": {"name": "The Resistance", "year": 2009},
                            "tag": {"recording": [{"tag": "alternative rock", "count": 5}]},
                        }
                    }
                )
            if url.endswith("/similar-recordings/json") or url.endswith("/similar-artists/json"):
                return _FakeResponse([])
            raise AssertionError(f"Unexpected GET {url}")

        with (
            patch("muse.enricher.requests.get", side_effect=fake_get),
            patch("muse.enricher.requests.post", return_value=_FakeResponse([])),
        ):
            res = enrich_once(self.db, limit=5, permissions={"enrichment": True})

        self.assertTrue(res["worked"])
        self.assertEqual(res["mbid"], 1)
        self.assertEqual(res["meta"], 1)
        self.assertEqual(res["tags"], 1)
        m1 = json.loads(self.db.execute("select meta from tracks where id=?", (t1,)).fetchone()[0])
        self.assertEqual(m1["mbid"], "mbid-uprising")
        self.assertEqual(m1["artist_mbid"], "ambid-muse")
        self.assertEqual(m1["year"], 2009)

    def test_mbid_lookup_with_listenbrainz_token_and_auth_fallback(self):
        t1 = upsert(self.db, {"artist": "Muse", "title": "Hysteria"}, "import")
        t2 = upsert(self.db, {"artist": "Radiohead", "title": "Creep"}, "import")
        self.db.commit()

        seen = []

        def fake_get(url, params=None, headers=None, timeout=None, allow_redirects=False):
            seen.append((url, params, headers))
            if url.endswith("/metadata/lookup/"):
                if params["artist_name"] == "Muse":
                    return _FakeResponse(
                        {
                            "recording_mbid": "mbid-hysteria",
                            "artist_mbids": ["ambid-muse"],
                            "release_name": "Absolution",
                        }
                    )
                # Simulate rejected token on second track -> must fall back to public search
                return _FakeResponse({"error": "bad token"}, status_code=401)
            if url.endswith("/recording-search/json"):
                return _FakeResponse(
                    [
                        {
                            "recording_mbid": "mbid-creep",
                            "artist_credit_name": "Radiohead",
                            "recording_name": "Creep",
                            "release_name": "Pablo Honey",
                            "artist_credit_mbids": ["ambid-rh"],
                        }
                    ]
                )
            if url.endswith("/metadata/recording/"):
                return _FakeResponse({})
            if url.endswith("/similar-recordings/json") or url.endswith("/similar-artists/json"):
                return _FakeResponse([])
            raise AssertionError(f"Unexpected GET {url}")

        with (
            patch.dict(os.environ, {"LISTENBRAINZ_TOKEN": "secret-tok"}),
            patch("muse.enricher.requests.get", side_effect=fake_get),
            patch("muse.enricher.requests.post", return_value=_FakeResponse([])),
            self.assertLogs("muse.enricher", level="WARNING"),
        ):
            res = enrich_once(self.db, limit=5, permissions={"listenbrainz": True})

        self.assertEqual(res["mbid"], 2)
        lookup_calls = [hdrs for url, _, hdrs in seen if url.endswith("/metadata/lookup/")]
        self.assertEqual(len(lookup_calls), 2)
        self.assertEqual(lookup_calls[0]["Authorization"], "Token secret-tok")
        m1 = json.loads(self.db.execute("select meta from tracks where id=?", (t1,)).fetchone()[0])
        m2 = json.loads(self.db.execute("select meta from tracks where id=?", (t2,)).fetchone()[0])
        self.assertEqual(m1["mbid"], "mbid-hysteria")
        self.assertEqual(m2["mbid"], "mbid-creep")
        self.assertEqual(m2["artist_mbid"], "ambid-rh")

    def test_mbid_non_json_marks_done_while_5xx_stays_pending(self):
        upsert(self.db, {"artist": "Unknown", "title": "NonJson"}, "import")
        self.db.commit()

        # Non-JSON 200 response must mark mbid_at so it does not retry forever
        with patch(
            "muse.enricher.requests.get",
            return_value=_FakeResponse(ValueError("not json"), status_code=200),
        ):
            res = enrich_once(self.db, limit=5, permissions={"listenbrainz": True})
        self.assertEqual(res["errors"], 0)
        self.assertEqual(enrich_status(self.db)["pending_mbid"], 0)

        # Transient 503 must leave pending_mbid=1
        upsert(self.db, {"artist": "Retry", "title": "ServerErr"}, "import")
        self.db.commit()
        with (
            patch(
                "muse.enricher.requests.get",
                return_value=_FakeResponse({}, status_code=503),
            ),
            self.assertLogs("muse.enricher", level="WARNING"),
        ):
            res2 = enrich_once(self.db, limit=5, permissions={"listenbrainz": True})
        self.assertGreaterEqual(res2["errors"], 1)
        self.assertEqual(enrich_status(self.db)["pending_mbid"], 1)

    def test_full_listenbrainz_three_pass_pipeline(self):
        t1 = upsert(
            self.db,
            {"artist": "Queen feat. Someone", "title": "Bohemian Rhapsody (Remastered 2011)"},
            "import",
        )
        # Existing library track that also appears in similar recordings must stay candidate=0
        t_existing = upsert(self.db, {"artist": "David Bowie", "title": "Heroes"}, "import")
        self.db.commit()

        seen_gets = []

        def fake_get(url, params=None, headers=None, timeout=None, allow_redirects=False):
            seen_gets.append((url, params))
            if url.endswith("/recording-search/json"):
                if "Queen" in params["query"]:
                    return _FakeResponse(
                        [
                            {
                                "recording_mbid": "mbid-queen-1",
                                "artist_credit_name": "Queen",
                                "recording_name": "Bohemian Rhapsody",
                                "artist_credit_mbids": ["ambid-queen"],
                                "release_name": "A Night at the Opera",
                            }
                        ]
                    )
                return _FakeResponse([])
            if url.endswith("/metadata/recording/"):
                self.assertEqual(params["inc"], "artist tag release")
                return _FakeResponse(
                    {
                        "mbid-queen-1": {
                            "recording": {"name": "Bohemian Rhapsody", "length": 354000},
                            "artist": {
                                "artists": [{"artist_mbid": "ambid-queen", "name": "Queen"}]
                            },
                            "release": {"name": "A Night at the Opera", "date": "1975-11-21"},
                            "tag": {
                                "recording": [
                                    {"tag": "Classic Rock", "count": 10, "genre_mbid": "g1"},
                                    {"tag": "Opera Rock", "count": 5, "genre_mbid": "g2"},
                                ],
                                "artist": [{"tag": "British", "count": 8}],
                            },
                        }
                    }
                )
            if url.endswith("/similar-recordings/json"):
                return _FakeResponse(
                    [
                        {
                            "recording_mbid": "mbid-bowie",
                            "artist_credit_name": "David Bowie",
                            "recording_name": "Heroes",
                            "release_name": "Heroes",
                            "score": 80,
                        },
                        {
                            "recording_mbid": "mbid-new",
                            "artist_credit_name": "Pink Floyd",
                            "recording_name": "Time",
                            "release_name": "The Dark Side of the Moon",
                            "score": 100,
                        },
                    ]
                )
            if url.endswith("/similar-artists/json"):
                return _FakeResponse(
                    [
                        {"artist_mbid": "ambid-bowie", "name": "David Bowie", "score": 90},
                        {"artist_mbid": "ambid-pf", "name": "Pink Floyd", "score": 45},
                    ]
                )
            raise AssertionError(f"Unexpected GET {url}")

        def fake_post(url, json=None, headers=None, timeout=None, allow_redirects=False):
            self.assertTrue(url.endswith("/popularity/recording"))
            return _FakeResponse(
                [
                    {
                        "recording_mbid": "mbid-queen-1",
                        "total_listen_count": 50000,
                        "total_user_count": 2000,
                    }
                ]
            )

        with (
            patch("muse.enricher.requests.get", side_effect=fake_get),
            patch("muse.enricher.requests.post", side_effect=fake_post),
        ):
            res = enrich_once(self.db, limit=10, permissions={"listenbrainz": True})

        self.assertTrue(res["worked"])
        self.assertEqual(res["mbid"], 1)
        self.assertEqual(res["meta"], 1)
        self.assertGreaterEqual(res["tags"], 3)
        self.assertEqual(res["links"], 2)
        self.assertEqual(res["candidates"], 1)
        self.assertEqual(res["artist_links"], 2)

        # Verify cleaned artist/title were passed to public recording-search
        search_queries = [p["query"] for u, p in seen_gets if u.endswith("/recording-search/json")]
        self.assertIn("Queen Bohemian Rhapsody", search_queries)

        # Check track 1 meta
        m1 = json.loads(self.db.execute("select meta from tracks where id=?", (t1,)).fetchone()[0])
        self.assertEqual(m1["mbid"], "mbid-queen-1")
        self.assertEqual(m1["year"], 1975)
        self.assertEqual(m1["album"], "A Night at the Opera")
        self.assertIn("classic rock", m1["genre"])
        self.assertGreater(m1["popularity"], 0.7)

        # Check track_tags
        tags = dict(
            self.db.execute(
                "select tag, weight from track_tags where tid=? and source='listenbrainz'", (t1,)
            ).fetchall()
        )
        self.assertEqual(tags["classic rock"], 1.0)
        self.assertIn("opera rock", tags)
        self.assertIn("british", tags)

        # Existing library track was NOT turned into a candidate
        row_existing = self.db.execute(
            "select candidate, origin, meta from tracks where id=?", (t_existing,)
        ).fetchone()
        self.assertEqual(row_existing["candidate"], 0)
        self.assertEqual(row_existing["origin"], "import")
        self.assertEqual(json.loads(row_existing["meta"])["mbid"], "mbid-bowie")

        # Newly discovered track has candidate=1 and origin='discovery'
        row_cand = self.db.execute(
            "select id, candidate, origin from tracks where artist='Pink Floyd'"
        ).fetchone()
        self.assertEqual(row_cand["candidate"], 1)
        self.assertEqual(row_cand["origin"], "discovery")

        # Check links and artist_links
        links = dict(self.db.execute("select candidate, strength from links where seed=?", (t1,)).fetchall())
        self.assertAlmostEqual(links[row_cand["id"]], 1.0, places=3)
        self.assertAlmostEqual(links[t_existing], 0.8, places=3)

        alinks = dict(
            self.db.execute(
                "select cand_artist, strength from artist_links where seed_artist='queen' and source='listenbrainz'"
            ).fetchall()
        )
        self.assertAlmostEqual(alinks["david bowie"], 1.0, places=3)
        self.assertAlmostEqual(alinks["pink floyd"], 0.5, places=3)

        # Status reflects completed library MBID & links; newly added candidate with mbid is pending_meta
        st = enrich_status(self.db)
        self.assertEqual(st["library"], 2)
        self.assertEqual(st["candidates"], 1)
        self.assertEqual(st["pending_mbid"], 0)
        self.assertEqual(st["pending_links"], 0)

    def test_ytmusic_watch_playlist_and_lastfm(self):
        t1 = upsert(
            self.db,
            {"artist": "Muse", "title": "Blockades", "youtube": "0123456789A"},
            "import",
        )
        self.db.commit()

        fake_yt = MagicMock()
        fake_yt.get_watch_playlist.return_value = {
            "tracks": [
                {"title": "Blockades", "artists": [{"name": "Muse"}], "videoId": "0123456789A"},
                {
                    "title": "Algorithm",
                    "artists": [{"name": "Muse"}],
                    "videoId": "1123456789B",
                    "album": {"name": "Simulation Theory"},
                    "length": "4:05",
                },
                {
                    "title": "Hyper Music",
                    "artists": [{"name": "Royal Blood"}],
                    "videoId": "2123456789C",
                    "length": "3:20",
                },
            ]
        }

        def fake_lfm_get(url, params=None, headers=None, timeout=None, allow_redirects=False):
            method = params["method"]
            if method == "track.getTopTags":
                return _FakeResponse(
                    {"toptags": {"tag": [{"name": "Synth Rock", "count": 90}, {"name": "Alt", "count": 40}]}}
                )
            if method == "track.getSimilar":
                return _FakeResponse(
                    {
                        "similartracks": {
                            "track": [
                                {"name": "Pressure", "artist": {"name": "Muse"}, "match": "0.77"}
                            ]
                        }
                    }
                )
            if method == "artist.getSimilar":
                return _FakeResponse(
                    {"similarartists": {"artist": [{"name": "Placebo", "match": "0.82"}]}}
                )
            raise AssertionError(f"Unexpected Last.fm method {method}")

        with (
            patch.dict(os.environ, {"LASTFM_API_KEY": "test-key"}),
            patch("muse.enricher.YTMusic", return_value=fake_yt),
            patch("muse.enricher.requests.get", side_effect=fake_lfm_get),
        ):
            res = enrich_once(self.db, limit=5, permissions={"ytmusic": True, "lastfm": True})

        self.assertTrue(res["worked"])
        self.assertEqual(res["candidates"], 3)
        self.assertEqual(res["links"], 3)
        self.assertEqual(res["tags"], 2)
        self.assertGreaterEqual(res["artist_links"], 2)

        lfm_tags = dict(
            self.db.execute(
                "select tag, weight from track_tags where tid=? and source='lastfm'", (t1,)
            ).fetchall()
        )
        self.assertAlmostEqual(lfm_tags["synth rock"], 0.9, places=3)

        lfm_artists = dict(
            self.db.execute(
                "select cand_artist, strength from artist_links where seed_artist='muse' and source='lastfm'"
            ).fetchall()
        )
        self.assertAlmostEqual(lfm_artists["placebo"], 0.82, places=3)

    def test_network_errors_and_429_never_crash_or_mark_done(self):
        upsert(self.db, {"artist": "Muse", "title": "Uprising"}, "import")
        self.db.commit()

        with (
            patch("muse.enricher.requests.get", side_effect=requests.Timeout("timed out")),
            self.assertLogs("muse.enricher", level="WARNING"),
        ):
            res = enrich_once(self.db, permissions={"listenbrainz": True})

        self.assertEqual(res["mbid"], 0)
        self.assertGreaterEqual(res["errors"], 1)
        # Track must remain pending so it retries later
        st = enrich_status(self.db)
        self.assertEqual(st["pending_mbid"], 1)
        self.assertEqual(st["pending_links"], 1)

        # HTTP 429 rate-limit also handled cleanly
        with (
            patch(
                "muse.enricher.requests.get",
                return_value=_FakeResponse({}, status_code=429, headers={"Retry-After": "10"}),
            ),
            self.assertLogs("muse.enricher", level="WARNING"),
        ):
            res2 = enrich_once(self.db, permissions={"listenbrainz": True})
        self.assertGreaterEqual(res2["errors"], 1)
        self.assertEqual(enrich_status(self.db)["pending_mbid"], 1)

    def test_process_enrichment_daemon_respects_permissions_and_stops(self):
        self.db.execute("insert or replace into settings values('permissions', ?)", (json.dumps({"listenbrainz": True}),))
        self.db.commit()

        stop = threading.Event()
        calls = []

        @contextmanager
        def fake_ctx():
            yield

        def fake_enrich(con, *, limit=20, permissions=None):
            calls.append((limit, permissions))
            stop.set()
            return {"worked": False}

        with patch("muse.enricher.enrich_once", side_effect=fake_enrich):
            process_enrichment(
                fake_ctx,
                lambda: self.db,
                stop_event=stop,
                idle_sleep=0.01,
                active_sleep=0.01,
                batch_limit=7,
            )

        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0], 7)
        self.assertTrue(calls[0][1]["listenbrainz"])


class TestLibraryRelatedAndMatching(unittest.TestCase):
    def test_clean_helpers_and_related_strips_noise_and_fuzzy_fallback(self):
        self.assertEqual(clean_title("Bohemian Rhapsody (Remastered 2011)"), "Bohemian Rhapsody")
        self.assertEqual(clean_title("Song - 2020 Remaster"), "Song")
        self.assertEqual(clean_title("Track (feat. Guest) [Remastered]"), "Track")
        self.assertEqual(clean_artist("Artist feat. Guest"), "Artist")

        rec = {
            "recording_mbid": "mbid-1",
            "artist_credit_name": "Queen",
            "recording_name": "Bohemian Rhapsody",
        }
        sim = {
            "recording_mbid": "mbid-2",
            "artist_credit_name": "David Bowie",
            "recording_name": "Starman",
            "release_name": "Ziggy Stardust",
            "score": 42,
        }
        with patch("library.get_json", side_effect=[[rec], [sim], [sim]]) as mock_get:
            out = related("Queen feat. Friends", "Bohemian Rhapsody (Remastered 2011)")
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0][0]["artist"], "David Bowie")
        self.assertEqual(mock_get.call_args_list[0].args[1]["query"], "Queen Bohemian Rhapsody")

        # Fuzzy fallback when ListenBrainz title has slight punctuation/spelling diff
        fuzzy_rec = {
            "recording_mbid": "mbid-3",
            "artist_credit_name": "System of a Down",
            "recording_name": "Chop Suey!",
        }
        with patch("library.get_json", side_effect=[[fuzzy_rec], [sim], [sim]]):
            out_fuzzy = related("System Of A Down", "Chop Suey")
        self.assertEqual(len(out_fuzzy), 1)

        # Completely unrelated hit is still rejected
        wrong_rec = {
            "recording_mbid": "mbid-bad",
            "artist_credit_name": "Totally Different Band",
            "recording_name": "Unrelated Track",
        }
        with patch("library.get_json", return_value=[wrong_rec]):
            self.assertEqual(related("Muse", "Blockades"), [])

    def test_russian_version_qualifiers_and_ru_en_normalization(self):
        pairs = [
            ("Песня (Ремикс)", "Песня (Remix)", "remix"),
            ("Песня (Лайв)", "Песня (Live)", "live"),
            ("Песня (Акустика)", "Песня (Acoustic)", "acoustic"),
            ("Песня (Кавер)", "Песня (Cover)", "cover"),
            ("Песня (Инструментал)", "Песня (Instrumental)", "instrumental"),
            ("Песня (Концерт)", "Песня (Concert)", "concert"),
            ("Песня (Демо)", "Песня (Demo)", "demo"),
            ("Песня (Мэшап)", "Песня (Mashup)", "mashup"),
            ("Песня (Замедленная)", "Песня (Slowed)", "slowed"),
            ("Песня (Ускоренная)", "Песня (Sped)", "sped"),
        ]
        for ru, en, canonical in pairs:
            self.assertEqual(_version_tokens(ru), {canonical}, msg=ru)
            self.assertEqual(_version_tokens(en), {canonical}, msg=en)
            self.assertTrue(_compatible_version(ru, en), msg=f"{ru} <-> {en}")
            self.assertFalse(_compatible_version("Песня", ru), msg=f"orig vs {ru}")

        wanted = Recording("Кино", "Группа крови", 0)
        good = Hit(Recording("Кино", "Группа крови", 280), "ok", YtDlpAsset("https://example/ok"))
        bad = [
            Hit(Recording("Кино", "Группа крови (Замедленная)", 310), "b1", YtDlpAsset("u")),
            Hit(Recording("Кино", "Группа крови (Ремикс)", 250), "b2", YtDlpAsset("u")),
            Hit(Recording("Кино", "Группа крови (Кавер)", 260), "b3", YtDlpAsset("u")),
            Hit(Recording("Кино", "Группа крови (Лайв)", 290), "b4", YtDlpAsset("u")),
        ]
        self.assertEqual(choose(wanted, [*bad, good], pick_best=True), good)
        self.assertIsNone(choose(wanted, bad, pick_best=True))

        wanted_remix = Recording("Кино", "Группа крови (Ремикс)", 0)
        en_remix = Hit(Recording("Кино", "Группа крови (Remix)", 250), "r1", YtDlpAsset("u"))
        self.assertEqual(choose(wanted_remix, [good, en_remix], pick_best=True), en_remix)

    def test_trainer_uses_C_parameter_not_alpha(self):
        src = (Path(__file__).resolve().parent.parent / "trainer.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        lr_calls = [
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "LogisticRegression"
        ]
        self.assertEqual(len(lr_calls), 1)
        kw_names = {kw.arg for kw in lr_calls[0].keywords}
        self.assertIn("C", kw_names)
        self.assertNotIn("alpha", kw_names)


if __name__ == "__main__":
    unittest.main()
