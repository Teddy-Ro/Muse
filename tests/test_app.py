import io
import json
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import app
from engine import WEIGHTS, config, identity
from library import parse, related


def wav():
    data = io.BytesIO()
    with wave.open(data, "wb") as f:
        f.setparams((1, 2, 8000, 0, "NONE", "none"))
        f.writeframes(b"\x00" * 16000)
    data.seek(0)
    return data


class TestApp(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        p = patch.multiple(app, DATA=Path(td.name), PASSWORD=None, CLOUD=None)
        p.start()
        self.addCleanup(p.stop)
        app.initialize()
        self.client = app.app.test_client()

    def post(self, url, **data):
        r = self.client.post("/api/" + url, json=data, headers={"X-Wave": "1"})
        self.assertEqual(r.status_code, 200, r.data)
        return r.json

    def rows(self, audio=False, **cfg):
        return self.post("wave", cfg={"explore": 0, "spacing": 0, **cfg}, audio=audio)["rows"]

    def test_guard(self):
        self.assertEqual(self.client.post("/api/import", json={"text": "A - B"}).status_code, 403)
        self.assertEqual(self.client.get("/api/state", headers={"Host": "example.org"}).status_code, 403)
        with patch.object(app, "PASSWORD", "пароль"):
            self.assertEqual(self.client.get("/api/state").status_code, 401)
            self.post("login", password="пароль")
            self.assertEqual(self.client.get("/api/state").status_code, 200)
            # Persistent secret.key written in DATA survives initialize() re-runs
            key_file = app.DATA / "secret.key"
            self.assertTrue(key_file.is_file())
            saved_key = key_file.read_text(encoding="utf-8").strip()
            self.assertGreaterEqual(len(saved_key), 32)
            app.initialize()
            self.assertEqual(app.app.config["SECRET_KEY"], saved_key)
            self.assertEqual(self.client.get("/api/state").status_code, 200)
            self.post("logout")
            self.assertEqual(self.client.get("/api/state").status_code, 401)

    def test_controls_and_presets(self):
        c = config({"novelty": 35, "ai": -0.5, "weights": {"sound": 0.22}})
        self.assertEqual((c["novelty"], c["ai"], c["weights"]["sound"]), (1, 0, 0.22))
        with self.assertRaises(ValueError):
            config({"start": 2020, "end": 1999})
        s = self.post("settings", cfg=c, preset="Своё")
        self.assertEqual(s["presets"]["Своё"], c)
        self.assertFalse(self.post("settings", preset="Своё", remove=True)["presets"])

    def test_formats(self):
        self.assertEqual(list(parse("Artist Name(s),Track Name\nA,B")), [{"artist": "A", "title": "B"}])
        self.assertEqual(
            list(parse("#EXTM3U\n#EXTINF:111,А — Б\ntrack.mp3")), [{"artist": "А", "title": "Б"}]
        )
        self.assertEqual(
            list(parse('[{"track":{"artists":[{"name":"A"}],"name":"B"}}]'))[0]["artist"], "A"
        )
        self.assertEqual(identity("A", "Song (2020 Remaster)"), identity("a", "song"))
        self.assertEqual(identity("A", "Song (Radio Edit)", False), identity("a", "song"))

    def test_muse(self):
        seed = self.post("import", demo=True)["seed"]
        self.assertEqual(self.rows(audio=True), [])
        self.assertEqual(len(self.rows(source="track", seed=seed)), 15)
        for src in ("track", "artist"):
            r = self.rows(source=src, seed=seed if src == "track" else "Muse", spacing=6, novelty=1)
            self.assertEqual(len(set(x["artist"] for x in r)), 4)
            self.assertEqual(r[0]["title"], "Machine")

    def test_import_and_upload(self):
        self.post("import", text="Muse — Blockades\nMuse - Blockades", name="Рок")
        self.assertEqual(self.rows(novelty=1), [])
        r = self.client.post(
            "/api/upload", data={"file": (wav(), "Muse - Blockades.wav")}, headers={"X-Wave": "1"}
        )
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(len(self.rows(audio=True, source="list", seed=1)), 1)
        self.assertEqual(self.client.get("/api/state").json["stats"]["total"], 1)
        with self.client.get("/api/play/1", headers={"Range": "bytes=0-3"}) as r:
            self.assertEqual(r.status_code, 206)
            self.assertEqual(r.data, b"RIFF")
        self.post("list", pid=1, delete=True)
        self.assertEqual(len(self.rows(novelty=1)), 1)

    def test_feedback(self):
        self.post("import", text="A - A\nB - B\nC - C")
        self.post("event", id=1, action="progress", fraction=0.55)
        self.post("event", id=2, action="skip", fraction=0.05)
        self.assertEqual([x["id"] for x in self.rows(novelty=1)], [3])
        self.assertEqual(len(self.rows(novelty=1, familiar=0.6, cooldown=0)), 3)
        self.assertEqual(len(self.rows(source="recent")), 2)
        self.post("event", id=3, action="like", features={"sound": 1})
        self.assertEqual([x["id"] for x in self.rows(mode="forgotten")], [3])
        self.assertGreater(self.client.get("/api/state").json["learned"]["sound"], WEIGHTS["sound"])
        self.assertEqual(self.post("rollback", id=0)["learned"], WEIGHTS)
        self.post("settings", cfg={"auto": False})
        self.assertEqual(
            self.post("event", id=1, action="more", features={"sound": 0.8})["learned"], WEIGHTS
        )

    def test_ai_and_artist(self):
        self.post("import", text="A - A\nB - B")
        self.post("attributes", id=1, meta={"ai": 0.8})
        self.assertEqual(len(self.rows(ai=0.8)), 1)
        self.assertEqual(len(self.rows(ai=0.81)), 2)
        self.post("artist", artist="A", rule="allow")
        self.assertEqual(len(self.rows(ai=0.8)), 2)
        self.post("artist", artist="a", rule="block")
        self.post("event", id=2, action="report")
        self.assertEqual(self.rows(ai=0.99), [])

    def test_filters(self):
        self.post(
            "import",
            text=json.dumps(
                [
                    dict(
                        artist="Muse",
                        title="x",
                        language="en",
                        genre="Rock, synth",
                        year=2018,
                        energy=0.8,
                        valence=0.5,
                        popularity=0.9,
                        vocals="Мужской",
                    ),
                    dict(artist="Other", title="y"),
                ]
            ),
        )
        self.assertEqual(
            len(self.rows(start=2000, end=2020, genres="rock", languages="en", vocals="Мужской")), 1
        )
        self.assertEqual(len(self.rows(noLanguages="en")), 1)
        self.assertEqual(len(self.rows(noGenres="synth")), 1)
        self.assertEqual(
            self.rows(energy=0.8, valence=0.5, popularity=0.9, strict=True)[0]["why"]["features"][
                "mood"
            ],
            1,
        )

    def test_cloud(self):
        p = app.DATA / "mount"
        p.mkdir()
        for name in ["A - A", "B - B"]:
            (p / (name + ".wav")).write_bytes(wav().getvalue())
        with patch.multiple(app, CLOUD=str(p), LIMIT=17000):
            self.assertEqual(self.post("scan")["count"], 2)
            self.post("event", id=1, action="like")
            for i in (1, 2):
                with self.client.get("/api/play/" + str(i)) as r:
                    self.assertEqual(r.status_code, 200)
            self.assertEqual([x.name for x in (app.DATA / "cache").iterdir()], ["1.wav"])

    def test_prefetch_settings(self):
        self.assertEqual(self.client.get("/api/state").json["prefetch"], 5)
        self.assertEqual(self.post("settings", prefetch=30)["prefetch"], 30)
        self.assertEqual(self.post("settings", cfg={}, preset="Test")["prefetch"], 30)
        for invalid in [-1, 31, 2.5, True, "5"]:
            r = self.client.post("/api/settings", json={"prefetch": invalid}, headers={"X-Wave": "1"})
            self.assertEqual(r.status_code, 400)
        self.assertEqual(self.client.get("/api/state").json["prefetch"], 30)

    def test_prefetch_window_and_eviction(self):
        p = app.DATA / "mount"
        p.mkdir()
        for name in ["A - A", "B - B", "C - C"]:
            (p / (name + ".wav")).write_bytes(wav().getvalue())
        with patch.multiple(app, CLOUD=str(p), LIMIT=33000):
            self.post("scan")
            self.post("settings", prefetch=0)
            self.assertFalse(self.post("prefetch", current=1, queue=[2])["cached"])
            self.post("settings", prefetch=1)
            self.assertFalse(self.post("prefetch", current=1, queue=[2, 3])["cached"])
            self.assertFalse(list((app.DATA / "cache").iterdir()))
            with self.client.get("/api/play/1") as r:
                self.assertEqual(r.status_code, 200)
            self.assertTrue(self.post("prefetch", current=1, queue=[2])["cached"])
            self.post("settings", prefetch=2)
            self.assertFalse(self.post("prefetch", current=1, queue=[2, 3])["cached"])
            self.assertEqual({x.name for x in (app.DATA / "cache").iterdir()}, {"1.wav", "2.wav"})
            self.assertTrue(self.post("prefetch", current=2, queue=[3])["cached"])
            self.assertEqual({x.name for x in (app.DATA / "cache").iterdir()}, {"2.wav", "3.wav"})
            self.assertFalse(any(t["plays"] for t in self.rows(audio=True)))

    def test_privacy_and_provider(self):
        with patch("app.related") as call:
            r = self.client.post(
                "/api/discover", json={"provider": "listenbrainz", "id": 1}, headers={"X-Wave": "1"}
            )
            self.assertEqual(r.status_code, 400)
            call.assert_not_called()
        rec = {"recording_mbid": "1", "artist_credit_name": "A", "recording_name": "X"}
        hit = {**rec, "recording_mbid": "2", "artist_credit_name": "B", "score": 17}
        with patch("library.get_json", side_effect=[[rec], [hit], [hit]]):
            self.assertEqual(len(related("A", "X")), 1)

    def test_vector_import(self):
        data = [
            dict(artist=str(i), title="x", vector=x, model="test", cf=x)
            for i, x in enumerate([[1, 0], [1, 0.05], [0, 1]])
        ]
        self.post("import", text=json.dumps(data))
        result = self.rows(source="track", seed=1)
        self.assertEqual(result[0]["id"], 2)
        self.assertIn("social", result[0]["why"]["features"])
        self.assertNotIn("vector", result[0]["meta"])

    def test_seed_preview_and_source(self):
        self.post("import", text="A — First\nA — Second\nB — Third", name="Test")
        s = self.post("seeds", cfg={"source": "list", "seed": 1})["seeds"]
        self.assertEqual({x["artist"] for x in s}, {"A", "B"})
        self.post("settings", permissions={"listenbrainz": True})
        with patch("app.related", return_value=[({"artist": "Similar", "title": "New"}, 0.8)]):
            self.post("discover", id=1, provider="listenbrainz")
        self.assertEqual(self.rows(source="list", seed=1, novelty=1)[0]["artist"], "Similar")

    def test_jamendo_revoke(self):
        self.post("settings", permissions={"jamendo": True})
        with (
            patch.object(app, "CLIENT", "demo"),
            patch(
                "app.jamendo",
                return_value=[
                    (
                        {"artist": "A", "title": "X", "share": "https://www.jamendo.com/track/1"},
                        "https://prod-1.storage.jamendo.com/example",
                    )
                ],
            ),
        ):
            self.post("discover", provider="jamendo", query="synth")
        self.assertEqual(len(self.rows(audio=True)), 1)
        self.assertEqual(self.client.get("/api/play/1").status_code, 302)
        self.post("settings", permissions={})
        self.assertEqual(self.client.get("/api/state").json["stats"]["playable"], 0)
        self.assertEqual(len(self.rows(audio=True)), 0)
        self.assertEqual(self.client.get("/api/play/1").status_code, 404)

    def test_artists_spacing(self):
        self.post("import", text="A — First\nA — Second\nB — Third")
        r = self.rows(spacing=1)
        self.assertTrue(all(a["artist"] != b["artist"] for a, b in zip(r, r[1:], strict=False)))

    def test_resume(self):
        for name in ("A - A.wav", "B - B.wav"):
            self.client.post("/api/upload", data={"file": (wav(), name)}, headers={"X-Wave": "1"})
        self.post("event", id=1, action="progress", position=0.35, fraction=0.35, queue=[2], wave=True)
        r = self.client.get("/api/resume").json
        self.assertEqual(r["position"], 0.35)
        self.assertEqual([x["id"] for x in r["rows"]], [1, 2])
        self.post("event", id=1, action="finish", fraction=1)
        self.assertFalse(self.client.get("/api/resume").json["rows"])

    def test_reactions_reach_similar_songs_by_other_artists(self):
        self.post(
            "import",
            text=json.dumps(
                [
                    dict(artist=artist, title="song", model="audio", vector=v)
                    for artist, v in [("любимый", [1, 0]), ("похожий", [1, 0.04]), ("другой", [0, 1])]
                ]
            ),
        )
        self.post("event", id=1, action="like")
        cfg = dict(auto=False, weights={k: int(k == "taste") for k in WEIGHTS}, source="track", seed="1")
        self.assertEqual(self.rows(**cfg)[0]["artist"], "похожий")
        self.assertEqual(self.rows(**cfg, likeBoost=0)[0]["artist"], "другой")
        self.post("event", id=1, action="dislike")
        scores = {t["artist"]: t["why"]["features"]["taste"] for t in self.rows()}
        self.assertLess(scores["похожий"], scores["другой"])

    def test_unrelated_embedding_spaces_are_not_mixed(self):
        self.post(
            "import",
            text=json.dumps(
                [
                    dict(artist=n, title="song", model=n, cohort=n, vector=[1, 0], cf=[1, 0])
                    for n in ("one", "two")
                ]
            ),
        )
        f = self.rows(source="track", seed="1")[0]["why"]["features"]
        self.assertNotIn("social", f)
        self.assertNotIn("sound", f)

    def test_expired_skip_penalty_does_not_follow_artist(self):
        self.post("import", text="A - A\nA - B\nB - C")
        self.post("event", id=1, action="skip", fraction=0.05)
        self.assertNotIn(1, [t["id"] for t in self.rows()])
        result = self.rows(cooldown=0)
        self.assertEqual(len({t["why"]["features"]["taste"] for t in result}), 1)

    def test_seek_preserves_actual_listened_fraction(self):
        self.client.post("/api/upload", data={"file": (wav(), "A - A.wav")}, headers={"X-Wave": "1"})
        self.post(
            "event",
            id=1,
            action="progress",
            position=0.96,
            ranges=[[0, 0.10], [0.9, 0.96]],
            fraction=0.16,
        )
        saved = self.client.get("/api/resume").json
        self.assertEqual(saved["ranges"], [[0, 0.10], [0.9, 0.96]])
        self.assertEqual(len(self.rows(novelty=1)), 1)
        self.post("event", id=1, action="leave", fraction=0.22)
        self.assertEqual(self.client.get("/api/resume").json["rows"], [])
        self.assertEqual(self.rows(novelty=1)[0]["plays"], 0)

    def test_context_without_history(self):
        self.post("import", text="A - one\nB - two\nC - three")

        def get(sign):
            r = self.post("wave", cfg={"explore": 0, "spacing": 0}, context=[[1, sign]], audio=False)
            return [t["id"] for t in r["rows"]]

        self.assertEqual(get(1)[0], 1)
        self.assertEqual(get(-1)[-1], 1)

    def test_features_are_separate_from_user_preferences(self):
        self.post("import", text="A - A", name="Я слушаю")
        self.post("event", id=1, action="like")
        records = [
            dict(artist=artist, title=artist, model="model", vector=v)
            for artist, v in [("A", [0, 1]), ("B", [0, 1]), ("C", [1, 0])]
        ]
        content = b"\n".join(json.dumps(t).encode() for t in records)
        r = self.client.post(
            "/api/features",
            headers={"X-Wave": "1"},
            data={"file": (io.BytesIO(content), "vectors.jsonl")},
        )
        self.assertEqual(r.json["count"], 3)
        self.assertEqual(self.client.get("/api/state").json["stats"]["likes"], 1)
        self.assertEqual([t["artist"] for t in self.rows(novelty=1)], ["B", "C"])
        self.assertEqual(self.post("seeds", cfg={})["seeds"], [{"artist": "A", "title": "A", "id": 1}])

    def test_feature_import_rollback(self):
        content = b'{"artist":"One","title":"First"}\n{bad json'
        r = self.client.post(
            "/api/features", headers={"X-Wave": "1"}, data={"file": (io.BytesIO(content), "bad.jsonl")}
        )
        self.assertEqual(r.status_code, 400)
        self.assertIn("2", r.json["error"])
        self.assertEqual(self.client.get("/api/state").json["stats"]["total"], 0)

    def test_artists_albums_and_album_filter(self):
        records = [
            dict(artist="Muse", title="One", album="Origin", year=2001),
            dict(artist="Muse", title="Two", album="Origin", year=2001),
            dict(artist="Muse", title="Three", album="   "),
            dict(artist="Кино", title="Звезда", album="Звезда по имени Солнце", year=1989),
            dict(artist="Beta", title="Solo"),
        ]
        self.post("import", text=json.dumps(records))
        cover_file = app.DATA / "covers" / "2.jpg"
        cover_file.write_bytes(b"img")

        artists = self.client.get("/api/artists?limit=2&offset=0").json
        self.assertTrue(artists["more"])
        self.assertEqual([r["name"] for r in artists["rows"]], ["Muse", "Beta"])
        self.assertEqual(artists["rows"][0]["count"], 3)
        self.assertEqual(artists["rows"][0]["cover"], "/api/cover/2")

        artists_page2 = self.client.get("/api/artists?limit=2&offset=2").json
        self.assertFalse(artists_page2["more"])
        self.assertEqual([r["name"] for r in artists_page2["rows"]], ["Кино"])

        artists_q = self.client.get("/api/artists?q=кин").json
        self.assertEqual([r["name"] for r in artists_q["rows"]], ["Кино"])

        albums = self.client.get("/api/albums?limit=1&offset=0").json
        self.assertTrue(albums["more"])
        self.assertEqual(albums["rows"][0]["name"], "Origin")
        self.assertEqual(albums["rows"][0]["artist"], "Muse")
        self.assertEqual(albums["rows"][0]["year"], 2001)
        self.assertEqual(albums["rows"][0]["count"], 2)
        self.assertEqual(albums["rows"][0]["cover"], "/api/cover/2")

        albums_all = self.client.get("/api/albums").json
        self.assertFalse(albums_all["more"])
        self.assertEqual(len(albums_all["rows"]), 2)

        albums_cyr = self.client.get("/api/albums?q=солнце").json
        self.assertEqual([r["name"] for r in albums_cyr["rows"]], ["Звезда по имени Солнце"])

        origin = self.client.get("/api/tracks?artist=Muse&album=Origin&limit=1&offset=0").json
        self.assertTrue(origin["more"])
        self.assertEqual(len(origin["rows"]), 1)
        self.assertEqual(origin["rows"][0]["meta"]["album"], "Origin")

        origin_all = self.client.get("/api/tracks?artist=Muse&album=Origin").json
        self.assertFalse(origin_all["more"])
        self.assertEqual({t["title"] for t in origin_all["rows"]}, {"One", "Two"})

        self.post("event", id=1, action="like")
        liked_artists = self.client.get("/api/artists?liked=1").json
        self.assertEqual([r["name"] for r in liked_artists["rows"]], ["Muse"])
        self.assertEqual(liked_artists["rows"][0]["count"], 1)

        liked_albums = self.client.get("/api/albums?liked=1").json
        self.assertEqual([r["name"] for r in liked_albums["rows"]], ["Origin"])
        self.assertEqual(liked_albums["rows"][0]["count"], 1)

        wave_liked = self.rows(source="liked")
        self.assertTrue(len(wave_liked) >= 1)
        seeds_liked = self.post("seeds", cfg={"source": "liked"})["seeds"]
        self.assertEqual([s["id"] for s in seeds_liked], [1])

        wave_album_exact = self.rows(source="album", seed="Muse\nOrigin")
        self.assertTrue({1, 2}.issubset({r["id"] for r in wave_album_exact}))
        seeds_album_exact = self.post("seeds", cfg={"source": "album", "seed": "Muse\nOrigin"})["seeds"]
        self.assertEqual({s["id"] for s in seeds_album_exact}, {1, 2})
        wave_album_name = self.rows(source="album", seed="Origin")
        self.assertTrue({1, 2}.issubset({r["id"] for r in wave_album_name}))
        seeds_album_name = self.post("seeds", cfg={"source": "album", "seed": "Origin"})["seeds"]
        self.assertEqual({s["id"] for s in seeds_album_name}, {1, 2})
        self.assertEqual(self.post("seeds", cfg={"source": "album", "seed": "Кино\nOrigin"})["seeds"], [])

        p1 = self.post("list", name="First List")["pid"]
        p2 = self.post("list", name="Second List")["pid"]
        self.post("list", pid=p1, id=1)
        ordered = self.client.get("/api/state").json["lists"]
        self.assertEqual(ordered[0]["id"], p1)
        self.assertEqual(ordered[1]["id"], p2)
