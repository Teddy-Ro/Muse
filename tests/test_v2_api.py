import io
import json
import os
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import app
from engine import DEFAULT
from muse.matching import Download, Hit, Recording, YtDlpAsset
from muse.providers import Catalogue, SoundCloud, Subsonic


def make_wav(seconds: float = 1.0, byte_fill: bytes = b"\x00") -> io.BytesIO:
    data = io.BytesIO()
    frames = max(1, int(8000 * seconds))
    with wave.open(data, "wb") as f:
        f.setparams((1, 2, 8000, 0, "NONE", "none"))
        f.writeframes(byte_fill * (frames * 2))
    data.seek(0)
    return data


class TestV2API(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)
        providers = Catalogue(
            {
                "subsonic": Subsonic("https://example.invalid", "secret-key"),
                "soundcloud": SoundCloud(),
            }
        )
        p = patch.multiple(app, DATA=self.root, PASSWORD=None, CLOUD=None, catalogue=providers)
        p.start()
        self.addCleanup(p.stop)
        app.initialize()
        self.client = app.app.test_client()
        ctx = app.app.app_context()
        ctx.push()
        self.addCleanup(ctx.pop)

    def post(self, url, **data):
        r = self.client.post("/api/" + url, json=data, headers={"X-Wave": "1"})
        self.assertEqual(r.status_code, 200, r.data)
        return r.json

    def test_schema_and_candidate_hiding_and_promotion(self):
        con = app.db()
        tables = {
            r[0] for r in con.execute("select name from sqlite_master where type='table'")
        }
        for required in ("track_tags", "artist_links", "embeddings", "clusters", "enrich_state", "bandit_state"):
            self.assertIn(required, tables)

        self.post(
            "import",
            text=json.dumps(
                [
                    {"artist": "Normal Artist", "title": "Normal Song", "album": "Normal Album"},
                    {"artist": "Cand One", "title": "Discovery One", "album": "Cand Album 1"},
                    {"artist": "Cand Two", "title": "Discovery Two", "album": "Cand Album 2"},
                ]
            ),
        )
        with con:
            con.execute("update tracks set candidate=1 where id in (2, 3)")

        # Normal endpoints hide candidates
        st = self.client.get("/api/state").json
        self.assertEqual(st["stats"]["total"], 1)
        self.assertIn("enrich", st)
        self.assertEqual(st["enrich"]["candidates"], 2)
        self.assertEqual(st["enrich"]["library"], 1)

        tracks = self.client.get("/api/tracks").json["rows"]
        self.assertEqual([t["id"] for t in tracks], [1])
        cands = self.client.get("/api/tracks?kind=candidates").json["rows"]
        self.assertEqual({t["id"] for t in cands}, {2, 3})
        artists = self.client.get("/api/artists").json["rows"]
        self.assertEqual([a["name"] for a in artists], ["Normal Artist"])
        albums = self.client.get("/api/albums").json["rows"]
        self.assertEqual([a["name"] for a in albums], ["Normal Album"])

        # Liking a candidate promotes it to library (candidate=0)
        self.post("event", id=2, action="like")
        self.assertEqual(self.client.get("/api/state").json["stats"]["total"], 2)
        self.assertEqual({t["id"] for t in self.client.get("/api/tracks").json["rows"]}, {1, 2})

        # Adding a candidate to a playlist also promotes it to library (candidate=0)
        self.post("list", name="Discoveries", id=3)
        self.assertEqual(self.client.get("/api/state").json["stats"]["total"], 3)
        self.assertEqual(self.client.get("/api/tracks?kind=candidates").json["rows"], [])

    def test_resume_persists_features_and_updates_bandit(self):
        for name in ("A - One", "B - Two", "C - Three"):
            r = self.client.post(
                "/api/upload",
                data={"file": (make_wav(1.0), name + ".wav")},
                headers={"X-Wave": "1"},
            )
            self.assertEqual(r.status_code, 200, r.data)

        self.post(
            "event",
            id=1,
            action="progress",
            position=14.25,
            ranges=[[0, 14.25]],
            queue=[2, 3],
            wave=True,
            features={"sound": 0.91, "taste": 0.77, "graph": 0.88, "cluster": 0.93},
            queueFeatures={
                "1": {"sound": 0.91, "taste": 0.77, "graph": 0.88, "cluster": 0.93},
                "2": {"sound": 0.62, "lists": 0.84, "graph": 0.71, "cluster": 0.66},
                "999": {"sound": 0.5},
            },
        )
        res = self.client.get("/api/resume").json
        self.assertEqual([row["id"] for row in res["rows"]], [1, 2, 3])
        self.assertEqual(res["position"], 14.25)
        self.assertEqual(
            res["rows"][0]["why"]["features"],
            {"sound": 0.91, "taste": 0.77, "graph": 0.88, "cluster": 0.93},
        )
        self.assertEqual(
            res["rows"][1]["why"]["features"],
            {"sound": 0.62, "lists": 0.84, "graph": 0.71, "cluster": 0.66},
        )
        self.assertNotIn("why", res["rows"][2])

        # Online learning updates both legacy weights and all 9 bandit signals (including graph & cluster)
        self.post("event", id=1, action="like", features=res["rows"][0]["why"]["features"])
        bandit_rows = app.db().execute("select k, value from bandit_state").fetchall()
        self.assertTrue(len(bandit_rows) >= 1)
        b_state = next(
            (json.loads(r["value"]) for r in bandit_rows if "mu" in json.loads(r["value"])),
            None,
        )
        self.assertIsNotNone(b_state)
        self.assertNotEqual(round(b_state["mu"][7], 6), 0.65)
        self.assertNotEqual(round(b_state["mu"][8], 6), 0.55)

    def test_vibes_map_and_rebalance_endpoints(self):
        # Seed a small library with 2 distinct playlists & mood/genre metadata
        rock = [
            {"artist": f"Rock {i}", "title": f"Heavy {i}", "genre": "rock, metal", "energy": 0.9, "valence": 0.25}
            for i in range(1, 6)
        ]
        chill = [
            {"artist": f"Chill {i}", "title": f"Dream {i}", "genre": "ambient, chill", "energy": 0.2, "valence": 0.75}
            for i in range(1, 6)
        ]
        self.post("import", text=json.dumps(rock), name="Heavy Rock")
        self.post("import", text=json.dumps(chill), name="Night Chill")

        # Rebuild vibes
        rebuilt = self.post("vibes/rebuild")
        vibes = rebuilt["vibes"]
        self.assertTrue(len(vibes) >= 1)
        first_id = vibes[0]["id"]

        # GET /api/vibes
        fetched = self.client.get("/api/vibes").json["vibes"]
        self.assertEqual(len(fetched), len(vibes))

        # Rename vibe and verify persistence across rebuild
        renamed = self.post(f"vibes/{first_id}", name="Мой ночной микс")
        self.assertEqual(renamed["vibe"]["name"], "Мой ночной микс")
        self.assertTrue(renamed["vibe"]["user_named"])
        bad_rename = self.client.post(
            f"/api/vibes/{first_id}", json={"name": "   "}, headers={"X-Wave": "1"}
        )
        self.assertEqual(bad_rename.status_code, 400)

        # /api/state includes lightweight vibes summary
        st = self.client.get("/api/state").json
        self.assertTrue(any(v["name"] == "Мой ночной микс" for v in st["vibes"]))

        # /api/map and /api/map/wave were removed cleanly
        self.assertEqual(self.client.get("/api/map").status_code, 404)
        self.assertEqual(
            self.client.post("/api/map/wave", json={}, headers={"X-Wave": "1"}).status_code, 404
        )

        # /api/wave with source='vibe'
        vibe_wave = self.post(
            "wave",
            cfg={"source": "vibe", "seed": str(first_id), "explore": 0, "spacing": 0},
            audio=False,
        )
        self.assertTrue(len(vibe_wave["rows"]) >= 1)
        self.assertIn("vibe", vibe_wave)

        # /api/wave/rebalance preserves prefix up to offset and returns vibe summary
        reb = self.post(
            "wave/rebalance",
            cfg={"explore": 0, "spacing": 0, "rebalanceOffset": 2},
            audio=False,
            exclude=[1],
            tail=[1],
            context=[[1, 1.0], [2, 1.0], [6, -1.0]],
            queue=[3, 4, 7, 8],
            offset=2,
        )
        self.assertEqual([r["id"] for r in reb["rows"][:2]], [3, 4])
        self.assertIn("vibe", reb)
        self.assertTrue(reb["vibe"]["active"])
        self.assertTrue(bool(reb["vibe"]["label"]))

    def test_enrich_endpoints(self):
        self.post("import", text="Artist A — Track A")
        st = self.client.get("/api/enrich/status").json
        for k in (
            "total",
            "library",
            "candidates",
            "with_mbid",
            "with_tags",
            "with_links",
            "with_embeddings",
            "pending_mbid",
            "pending_meta",
            "pending_links",
        ):
            self.assertIn(k, st)
        self.assertEqual(st["total"], 1)

        with patch("app.enrich_once", return_value={"mbid": 1, "meta": 0, "links": 0}) as mock_run:
            res = self.post("enrich/run", limit=5)
            mock_run.assert_called_once()
            self.assertEqual(mock_run.call_args.kwargs["limit"], 5)
            self.assertEqual(res["result"]["mbid"], 1)
            self.assertEqual(res["status"]["total"], 1)

    def test_replace_audio_version_preserves_metadata_and_deletes_old_file(self):
        self.post("settings", permissions={"subsonic": True})
        # Upload original track audio
        old_bytes = make_wav(1.0, b"\x00").getvalue()
        up = self.client.post(
            "/api/upload",
            data={"file": (io.BytesIO(old_bytes), "Original Artist - Original Title.wav")},
            headers={"X-Wave": "1"},
        )
        self.assertEqual(up.status_code, 200, up.data)
        tid = up.json["id"]

        # Like, add to playlist, and log play history
        self.post("event", id=tid, action="like")
        pl = self.post("list", name="Keep Me", id=tid)
        self.post("event", id=tid, action="play")
        old_path = app.db().execute("select path from tracks where id=?", (tid,)).fetchone()["path"]
        self.assertTrue((self.root / old_path).is_file())

        # Search for an alternative remix version (different title and different duration!)
        new_bytes = make_wav(2.0, b"\x01").getvalue()
        alt_hit = Hit(
            Recording("Other Uploader", "Original Title (Club Remix)", 2),
            "remix-ref-42",
            Download("https://example.invalid/remix", ".wav"),
        )
        with (
            patch.object(Subsonic, "search", return_value=[alt_hit]),
            patch("muse.audio.requests.get") as mock_get,
        ):
            resp = mock_get.return_value.__enter__.return_value
            resp.status_code, resp.headers = 200, {}
            resp.iter_content.return_value = [new_bytes]

            rows = self.post("sources/search", source="subsonic", query="Original Title remix")["rows"]
            token = rows[0]["token"]
            rep = self.post("sources/replace", id=tid, token=token)
            self.assertEqual(rep["id"], tid)
            self.assertTrue(rep["ready"])
            self.assertFalse(rep["streaming"])
            self.assertEqual(rep["queued"], 0)
            self.assertTrue(rep["track"]["playable"])
            # Old file deleted because unreferenced
            self.assertFalse((self.root / old_path).exists())

        # Verify track identity, like, playlist, and history are 100% untouched (no work_one() needed!)
        after = self.client.get(f"/api/track/{tid}").json
        self.assertEqual(after["artist"], "Original Artist")
        self.assertEqual(after["title"], "Original Title")
        self.assertTrue(after["liked"])
        self.assertTrue(after["playable"])
        self.assertEqual(
            [r["id"] for r in self.client.get(f"/api/tracks?list={pl['pid']}").json["rows"]], [tid]
        )
        hist = self.client.get("/api/history").json["rows"]
        self.assertTrue(any(h["track"]["id"] == tid for h in hist))

        # Audio served is immediately the new remix bytes
        with self.client.get(f"/api/play/{tid}") as r:
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.data, new_bytes)

        # Missing track returns 404
        r404 = self.client.post(
            "/api/sources/replace",
            json={"id": 99999, "token": token},
            headers={"X-Wave": "1"},
        )
        self.assertEqual(r404.status_code, 404)

    def test_sources_preview_download_and_ytdlp_without_mutating_db(self):
        self.post("settings", permissions={"subsonic": True, "soundcloud": True})
        wav_bytes = make_wav(1.0, b"\x02").getvalue()

        # 1. Direct Download asset preview
        dl_hit = Hit(
            Recording("Preview Artist", "Remix Cut", 1),
            "prev-dl-1",
            Download("https://example.invalid/preview.wav", ".wav"),
        )
        with (
            patch.object(Subsonic, "search", return_value=[dl_hit]),
            patch("muse.routes.requests.get") as mock_get,
        ):
            upstream = mock_get.return_value
            upstream.status_code = 200
            upstream.headers = {"Content-Type": "audio/wav"}
            upstream.iter_content.return_value = [wav_bytes]

            token = self.post("sources/search", source="subsonic", query="Remix Cut")["rows"][0]["token"]
            with self.client.get(f"/api/sources/preview?token={token}") as r:
                self.assertEqual(r.status_code, 200)
                self.assertEqual(r.mimetype, "audio/wav")
                self.assertEqual(r.data, wav_bytes)
            upstream.close.assert_called_once()

        # 2. YtDlpAsset HLS preview
        yt_hit = Hit(
            Recording("SC Artist", "Live Version", 120),
            "sc-ref-7",
            YtDlpAsset("https://soundcloud.com/example/live"),
        )
        with (
            patch.object(SoundCloud, "search", return_value=[yt_hit]),
            patch(
                "muse.routes.resolve_stream_info",
                return_value={
                    "url": "https://cdn.example/playlist.m3u8",
                    "ext": ".m4a",
                    "protocol": "m3u8_native",
                    "headers": {"User-Agent": "Test"},
                    "duration": 120,
                    "cover_url": "",
                    "album": "",
                },
            ),
            patch(
                "muse.routes._fetch_bytes",
                side_effect=[
                    b"#EXTM3U\n#EXT-X-MAP:URI=\"init.mp4\"\nseg1.m4s\nseg2.m4s\n",
                    b"INIT",
                    b"SEG1",
                    b"SEG2",
                ],
            ),
        ):
            sc_token = self.post("sources/search", source="soundcloud", query="Live Version")["rows"][0]["token"]
            with self.client.get(f"/api/sources/preview?token={sc_token}") as r:
                self.assertEqual(r.status_code, 200)
                self.assertEqual(r.mimetype, "audio/mp4")
                self.assertEqual(r.data, b"INITSEG1SEG2")

        # Database was NOT mutated by previews
        self.assertEqual(app.db().execute("select count(*) from tracks").fetchone()[0], 0)

        # Invalid token returns 400
        self.assertEqual(self.client.get("/api/sources/preview?token=bad-token").status_code, 400)

    def test_v2_features_clap_presets_and_local_encode(self):
        self.post("import", text="Metal Band — Fury\nChill Band — Rain")
        lines = [
            {
                "type": "clap_presets",
                "model": "clap-test",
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
                        "prompt": "calm night chill",
                        "vector": [0.0, 1.0, 0.0, 0.0],
                    },
                ],
            },
            {
                "artist": "Metal Band",
                "title": "Fury",
                "model": "clap-test",
                "vector": [0.98, 0.02, 0.0, 0.0],
                "mood_vec": [0.95, 0.05, 0.1, 0.05, 0.92, 0.2, 0.85],
                "energy": 0.92,
                "valence": 0.2,
                "bpm": 170,
                "genre": "metal, thrash",
                "tags": [{"tag": "metal", "weight": 0.95}],
                "map_x": -0.5,
                "map_y": 0.4,
                "cluster_id": 0,
                "map_model": "umap:clap-test",
            },
            {
                "artist": "Chill Band",
                "title": "Rain",
                "model": "clap-test",
                "vector": [0.02, 0.98, 0.0, 0.0],
                "mood_vec": [0.05, 0.4, 0.2, 0.95, 0.2, 0.5, 0.3],
                "energy": 0.2,
                "valence": 0.5,
                "bpm": 82,
                "genre": "ambient, chill",
                "tags": [{"tag": "chill", "weight": 0.9}],
                "map_x": 0.6,
                "map_y": -0.3,
                "cluster_id": 1,
                "map_model": "umap:clap-test",
            },
        ]
        payload = b"\n".join(json.dumps(x).encode("utf-8") for x in lines)
        r = self.client.post(
            "/api/features",
            headers={"X-Wave": "1"},
            data={"file": (io.BytesIO(payload), "features_delta.jsonl")},
        )
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.json["count"], 3)
        self.assertTrue(r.json["presets"])

        # /api/presets/clap returns presets without leaking vectors
        clap = self.client.get("/api/presets/clap").json
        self.assertIn("presets", clap)
        self.assertFalse(clap["localVibeUrl"])
        for p in clap["presets"]:
            self.assertNotIn("vector", p)

        # /api/state includes clapPresets and gdrive status
        st = self.client.get("/api/state").json
        self.assertIn("clapPresets", st)
        self.assertIn("gdrive", st)
        self.assertIn("localVibeUrl", st)

        # /api/wave with source="preset"
        w = self.post(
            "wave",
            cfg={"source": "preset", "seed": "aggressive_metal", "explore": 0, "spacing": 0},
            audio=False,
        )
        self.assertTrue(len(w["rows"]) >= 1)
        self.assertEqual(w["rows"][0]["artist"], "Metal Band")

        # /api/presets/encode without LOCAL_VIBE_URL returns 400
        r400 = self.client.post(
            "/api/presets/encode", json={"text": "мрачный синтвейв"}, headers={"X-Wave": "1"}
        )
        self.assertEqual(r400.status_code, 400)

        # /api/presets/encode with LOCAL_VIBE_URL forwards cleanly
        fake_resp = io.BytesIO(json.dumps({"vector": [0.5, 0.5, 0.0, 0.0], "model": "clap-local"}).encode())

        class _Ctx:
            def __enter__(self):
                return fake_resp

            def __exit__(self, *args):
                return False

        with (
            patch.dict(os.environ, {"LOCAL_VIBE_URL": "http://127.0.0.1:8769"}),
            patch("app.urlopen", return_value=_Ctx()),
        ):
            enc = self.post("presets/encode", text="ночной синтвейв")
            self.assertEqual(enc["model"], "clap-local")
            self.assertEqual(len(enc["vector"]), 4)

    def test_gdrive_endpoints_and_storage_badge(self):
        self.post("import", text="Drive Artist — Cloud Track")
        with app.db():
            app.db().execute("update tracks set path='gdrive/abc123.m4a' where id=1")

        # Track stored on gdrive is playable with storage='gdrive'
        tr = self.client.get("/api/track/1").json
        self.assertEqual(tr["storage"], "gdrive")
        self.assertTrue(tr["playable"])
        self.assertEqual(self.client.get("/api/state").json["stats"]["playable"], 1)

        # permissions.prefetch_pool persists via /api/settings
        s = self.post("settings", permissions={"prefetch_pool": True})
        self.assertTrue(s["permissions"]["prefetch_pool"])

        # /api/gdrive/status
        gs = self.client.get("/api/gdrive/status").json
        for k in (
            "configured",
            "remote",
            "rclone_available",
            "archived_tracks",
            "local_cache_tracks",
            "pending_audio_features",
            "daily_prefetched",
            "daily_limit",
            "target_pool",
            "last_sync",
        ):
            self.assertIn(k, gs)
        self.assertEqual(gs["archived_tracks"], 1)

        # /api/gdrive/sync exports pending manifest cleanly even when remote unconfigured
        sync = self.post("gdrive/sync")
        self.assertIn("manifest", sync)
        self.assertIn("features", sync)
        self.assertIn("status", sync)
        self.assertGreaterEqual(sync["manifest"]["pending"], 1)

        # /api/gdrive/prefetch returns stats cleanly
        with patch(
            "app.prefetch_batch",
            return_value={
                "attempted": 2,
                "downloaded": 1,
                "archived": 1,
                "daily_used": 1,
                "daily_limit": 500,
                "remaining_pool": 4999,
            },
        ) as mock_pf:
            pf = self.post("gdrive/prefetch", limit=10)
            mock_pf.assert_called_once()
            self.assertEqual(pf["downloaded"], 1)
            self.assertEqual(pf["archived"], 1)
            self.assertIn("status", pf)

    def test_album_cover_sharing_neural_endpoints_and_undeduped_versions(self):
        # 1. Shared album cover: 1 track has cover -> sibling tracks and /api/albums share it
        tracks = [
            {"artist": "Muse", "title": "New Born", "album": "Origin of Symmetry", "genre": "rock"},
            {"artist": "Muse", "title": "Bliss", "album": "Origin of Symmetry", "genre": "rock"},
            {"artist": "Muse", "title": "Space Dementia", "album": "Origin of Symmetry", "genre": "rock"},
            {"artist": "Tycho", "title": "Awake", "album": "Awake", "genre": "ambient"},
            {"artist": "Tycho", "title": "Montana", "album": "Awake", "genre": "ambient"},
        ]
        self.post("import", text=json.dumps(tracks), name="Albums Mix")
        (self.root / "covers" / "1.jpg").write_bytes(b"\xff\xd8\xff\xe0JFIF")

        t2 = self.client.get("/api/track/2").json
        self.assertEqual(t2["cover"], "/api/cover/2")
        with self.client.get("/api/cover/2") as cov_resp:
            self.assertEqual(cov_resp.status_code, 200)
            self.assertEqual(cov_resp.data, b"\xff\xd8\xff\xe0JFIF")

        albs = {a["name"]: a for a in self.client.get("/api/albums").json["rows"]}
        self.assertIsNotNone(albs["Origin of Symmetry"]["cover"])

        # 2. Neural endpoints
        ns0 = self.client.get("/api/neural/status").json
        self.assertIn("ready", ns0)
        tr = self.post("neural/train", epochs=2)
        self.assertIn("result", tr)
        self.assertTrue(tr["status"]["ready"])

        # 3. Undeduped search returns multiple versions with identical artist + title
        self.post("settings", permissions={"subsonic": True, "soundcloud": True})
        h_sub = Hit(Recording("Muse", "Bliss", 252), "sub-1", Download("https://example.invalid/1.wav", ".wav"))
        h_sc = Hit(Recording("Muse", "Bliss", 295), "sc-1", YtDlpAsset("https://soundcloud.com/muse/bliss-live"))
        with (
            patch.object(Subsonic, "search", return_value=[h_sub]),
            patch.object(SoundCloud, "search", return_value=[h_sc]),
        ):
            deduped = self.post("sources/search", query="Muse Bliss")["rows"]
            all_vers = self.post("sources/search", query="Muse Bliss", dedup=False)["rows"]
            self.assertEqual(len(deduped), 1)
            self.assertEqual(len(all_vers), 2)


if __name__ == "__main__":
    unittest.main()
