import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_app import wav

import app
from muse.audio import StagedAudio, download_ytdlp
from muse.cache import LibraryCache
from muse.covers import (
    cover_path,
    extract_embedded_cover,
    save_cover_url,
    upscale_thumbnail,
)
from muse.matching import (
    Download,
    Hit,
    Recording,
    Video,
    YtDlpAsset,
    choose,
    rank_candidates,
)
from muse.network import ProviderError, Throttled
from muse.providers import (
    Catalogue,
    Openverse,
    SoundCloud,
    Subsonic,
    YouTube,
    YouTubeMusic,
    YouTubeSearch,
)
from muse.stream import ActiveStream, streams


class TestSources(unittest.TestCase):
    def test_version_artist_and_duration(self):
        wanted = Recording("A", "Song", 121)

        def hit(artist, title, duration, ref):
            return Hit(Recording(artist, title, duration), ref, Video(ref))

        right = hit(" a ", "SONG", 122, "a")
        wrong = [hit("A", "Song (Live)", 121, "b"), hit("X", "Song", 121, "c"), hit("A", "Song", 210, "d")]
        self.assertEqual(choose(wanted, [*wrong, right, right]), right)
        self.assertIsNone(choose(wanted, wrong))
        self.assertIsNone(choose(wanted, [right, hit("A", "Song", 122, "e")]))

    def test_openverse_only_cc0_commons(self):
        row = {
            "title": "Track",
            "creator": "A",
            "duration": 121000,
            "id": "uuid",
            "source": "wikimedia_audio",
            "url": "https://upload.wikimedia.org/wikipedia/commons/1/11/Test.ogg",
            "license": "cc0",
            "license_url": "https://creativecommons.org/publicdomain/zero/1.0/",
        }
        bad = [
            dict(row, license="by"),
            dict(row, url="https://upload.wikimedia.org.example/a.ogg"),
            dict(row, url="http://127.0.0.1/test.wav"),
            dict(row, url=row["url"] + ".html"),
        ]
        with patch("muse.providers.read_json", return_value={"results": [row, *bad]}):
            hits = list(Openverse().search("Track"))
        self.assertEqual([h.song.duration for h in hits], [121])
        self.assertIsInstance(hits[0].asset, Download)

    def test_youtube_no_stream_or_download(self):
        row = {"title": "S", "artists": [{"name": "A"}], "videoId": "0123456789A", "duration_seconds": 123}
        with patch("muse.providers.YTMusic") as yt:
            yt.return_value.search.return_value = [row, dict(row, videoId="bad")]
            hits = list(YouTube().search("A S"))
        self.assertEqual(hits, [Hit(Recording("A", "S", 123), "0123456789A", Video("0123456789A"))])


class TestJobs(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)
        providers = Catalogue(
            {"subsonic": Subsonic("https://example.invalid", "secret-key"), "youtube": YouTube()}
        )
        settings = patch.multiple(app, DATA=self.root, PASSWORD=None, CLOUD=None, catalogue=providers)
        settings.start()
        self.addCleanup(settings.stop)
        app.initialize()
        self.client = app.app.test_client()
        context = app.app.app_context()
        context.push()
        self.addCleanup(context.pop)
        self.youtube = Hit(Recording("A", "Song", 122), "0123456789A", Video("0123456789A"))

    def post(self, path, **json):
        r = self.client.post("/api/" + path, json=json, headers={"X-Wave": "1"})
        self.assertEqual(r.status_code, 200, r.data)
        return r.json

    def test_automatic_import_and_existing_queue(self):
        self.post("import", text="B - Other")
        self.assertFalse(app.jobs().work_one())
        self.post("settings", permissions={"youtube": True, "automatic": True})
        self.post("import", text="A - Song\nA - Song")
        with patch.object(YouTube, "search", return_value=[self.youtube]) as search:
            self.assertTrue(app.jobs().work_one())
            self.assertFalse(app.jobs().work_one())
            search.assert_called_once_with("A Song")
        t = self.client.get("/api/track/2").json
        self.assertFalse(t["playable"])
        self.assertEqual(t["meta"]["youtube"], self.youtube.ref)
        self.assertEqual(self.client.get("/api/play/2").status_code, 404)
        self.assertEqual(self.post("sources/jobs", ids=[1, 2])["queued"], 1)
        self.post("settings", permissions={})
        with patch.object(YouTube, "search") as search:
            app.jobs().work_one()
            search.assert_not_called()

    def test_manual_upload_wins_and_never_overwritten(self):
        self.post("settings", permissions={"youtube": True, "automatic": True})
        self.post("import", text="A - Song")

        def upload(query):
            self.client.post("/api/upload", data={"file": (wav(), "A - Song.wav")}, headers={"X-Wave": "1"})
            return [self.youtube]

        with patch.object(YouTube, "search", side_effect=upload):
            app.jobs().work_one()
        track = self.client.get("/api/track/1").json
        self.assertTrue(track["playable"])
        self.assertNotIn("youtube", track["meta"])

    def test_search_and_select(self):
        self.post("settings", permissions={"youtube": True})
        with patch.object(YouTube, "search", return_value=[self.youtube]):
            row = self.post("sources/search", source="youtube", query="Song")["rows"][0]
            self.assertNotIn("asset", row)
            self.post("sources/add", token=row["token"])
            self.assertTrue(app.jobs().work_one())
        self.assertEqual(self.client.get("/api/track/1").json["meta"]["youtube"], self.youtube.ref)

    def test_subsonic_download_and_play(self):
        self.post("settings", permissions={"subsonic": True, "automatic": True})
        self.post("import", text="A - Song")
        self.post("event", id=1, action="like")
        response = {
            "subsonic-response": {
                "status": "ok",
                "searchResult3": {
                    "song": [{"artist": "A", "title": "Song", "suffix": "wav", "duration": 1, "id": "one"}]
                },
            }
        }
        with (
            patch("muse.providers.read_json", return_value=response),
            patch("muse.audio.requests.get") as get,
        ):
            r = get.return_value.__enter__.return_value
            r.status_code, r.headers = 200, {}
            r.iter_content.return_value = [wav().getvalue()]
            self.assertTrue(app.jobs().work_one())
            self.assertFalse(get.call_args.kwargs["allow_redirects"])
            self.assertEqual(get.call_args.kwargs["params"]["id"], "one")
        with self.client.get("/api/play/1") as r:
            self.assertEqual(r.data, wav().getvalue())
        rows = self.post("wave", cfg={}, audio=True)["rows"]
        self.assertEqual(rows[0]["origin"], "subsonic")
        self.assertTrue(rows[0]["liked"])
        self.assertNotIn("secret-key", str(self.client.get("/api/sources/jobs").json))

    def test_throttled_download_is_deferred_and_cancelable(self):
        self.post("settings", permissions={"subsonic": True, "automatic": True})
        self.post("import", text="A - Song")
        hit = Hit(Recording("A", "Song", 1), "one", Download("https://example.invalid", ".wav"))
        with (
            patch.object(Subsonic, "search", return_value=[hit]),
            patch("muse.audio.requests.get") as get,
        ):
            r = get.return_value.__enter__.return_value
            r.status_code, r.headers = 429, {"Retry-After": "20"}
            with self.assertLogs(level="WARNING"):
                self.assertTrue(app.jobs().work_one())
            self.assertFalse(app.jobs().work_one())
            self.assertEqual(app.jobs().summary(), {"pending": 1})
        self.post("sources/jobs", cancel=True)
        self.assertEqual(app.jobs().summary(), {"skipped": 1})
        self.assertEqual(list((self.root / "files").iterdir()), [])

    def test_invalid_audio_falls_back_to_video(self):
        self.post("settings", permissions={"subsonic": True, "youtube": True, "automatic": True})
        self.post("import", text="A - Song")
        hit = Hit(Recording("A", "Song"), "one", Download("https://example.invalid", ".wav"))
        with (
            patch.object(Subsonic, "search", return_value=[hit]),
            patch.object(YouTube, "search", return_value=[self.youtube]),
            patch("muse.audio.requests.get") as get,
            self.assertLogs(level="WARNING"),
        ):
            r = get.return_value.__enter__.return_value
            r.status_code, r.headers = 200, {}
            r.iter_content.return_value = [b"not music"]
            app.jobs().work_one()
        self.assertEqual(app.jobs().summary(), {"video": 1})
        self.assertFalse(list(self.root.glob("*.wav")))
        self.assertFalse(list((self.root / "files").iterdir()))

    def test_revoked_mid_search_and_tampered_selection(self):
        self.post("settings", permissions={"youtube": True, "automatic": True})
        self.post("import", text="A - Song")

        def revoke(query):
            self.post("settings", permissions={})
            return [self.youtube]

        with patch.object(YouTube, "search", side_effect=revoke):
            app.jobs().work_one()
        self.assertNotIn("youtube", self.client.get("/api/track/1").json["meta"])
        r = self.client.post("/api/sources/add", json={"token": "fake"}, headers={"X-Wave": "1"})
        self.assertEqual(r.status_code, 400)

    def test_batch_skips_hidden_and_files(self):
        self.post("import", text="A - Song\nB - Song\nC - Song")
        self.post("event", id=2, action="dislike")
        self.client.post("/api/upload", data={"file": (wav(), "C - Song.wav")}, headers={"X-Wave": "1"})
        self.post("settings", permissions={"youtube": True})
        self.assertEqual(self.post("sources/jobs", missing=True)["queued"], 1)
        self.assertEqual(self.post("sources/jobs", missing=True)["queued"], 0)
        self.assertEqual(self.client.get("/api/state").json["pending"], 1)

    def test_listenbrainz_queues_but_demo_does_not(self):
        self.post("settings", permissions={"youtube": True, "automatic": True, "listenbrainz": True})
        seed = self.post("import", demo=True)["seed"]
        self.assertFalse(app.jobs().work_one())
        with patch("app.related", return_value=[({"artist": "A", "title": "Song"}, 0.8)]):
            self.post("discover", provider="listenbrainz", id=seed)
        self.assertEqual(app.jobs().summary(), {"pending": 1})

    def test_restart_and_retry_openverse(self):
        source = Openverse()
        app.catalogue.providers["openverse"] = source
        self.post("settings", permissions={"openverse": True, "automatic": True})
        self.post("import", text="A - Song")
        app.initialize()
        row = {
            "title": "Song",
            "creator": "A",
            "duration": 1000,
            "id": "key",
            "source": "wikimedia_audio",
            "url": "https://upload.wikimedia.org/wikipedia/commons/1/11/Test.wav",
            "license": "cc0",
            "license_url": "https://creativecommons.org/publicdomain/zero/1.0/",
        }
        with (
            patch("muse.providers.read_json", return_value={"results": [row]}) as lookup,
            patch("muse.audio.requests.get") as get,
            patch("muse.providers.time.monotonic", return_value=1) as clock,
            patch("muse.jobs.time.time", return_value=1) as epoch,
        ):
            r = get.return_value.__enter__.return_value
            r.status_code, r.headers = 429, {"Retry-After": "10"}
            with self.assertLogs(level="WARNING"), app.app.app_context():
                self.assertTrue(app.jobs().work_one())
            self.assertFalse(app.jobs().work_one())
            clock.return_value = epoch.return_value = 15
            r.status_code, r.headers = 200, {}
            r.iter_content.return_value = [wav().getvalue()]
            self.assertTrue(app.jobs().work_one())
            self.assertEqual(lookup.call_count, 1)
        self.assertEqual(app.jobs().summary(), {"file": 1})
        self.assertEqual(self.client.get("/api/track/1").json["meta"]["openverse"], "key")

    def test_stream_lookup_obeys_revocation(self):
        from muse.providers import Jamendo

        app.catalogue.providers["jamendo"] = Jamendo("demo")
        self.post("settings", permissions={"jamendo": True, "automatic": True})
        self.post("import", text="A - Song")
        song = {
            "artist": "A",
            "title": "Song",
            "duration": 122,
            "share": "https://www.jamendo.com/track/100",
        }
        with patch(
            "muse.providers.jamendo", return_value=[(song, "https://prod-1.storage.jamendo.com/test")]
        ):
            self.assertTrue(app.jobs().work_one())
        self.assertEqual(self.client.get("/api/play/1").status_code, 302)
        self.post("settings", permissions={})
        self.assertEqual(self.client.get("/api/play/1").status_code, 404)


class TestSmartMatchingAndProviders(unittest.TestCase):
    def test_smart_matching_handles_uploads_and_rejects_versions(self):
        wanted = Recording("Rammstein", "Sonne", 0)
        good = Hit(
            Recording("bassyt", "Rammstein - Sonne (Official Audio)", 238),
            "sc1",
            YtDlpAsset("https://soundcloud.com/example/1"),
        )
        bad = [
            Hit(Recording("shuinore", "rammstein sonne ultra slowed", 136), "sc2", YtDlpAsset("u")),
            Hit(Recording("nzzz", "Rammstein - Sonne (guitar Cover)", 230), "sc3", YtDlpAsset("u")),
            Hit(Recording("edits", "Sonne (Instrumental)", 228), "sc4", YtDlpAsset("u")),
            Hit(Recording("fan", "Rammstein - Sonne (Live)", 240), "sc5", YtDlpAsset("u")),
        ]
        self.assertEqual(choose(wanted, [*bad, good], pick_best=True), good)
        self.assertIsNone(choose(wanted, bad, pick_best=True))

        pw = Recording("Powerwolf", "Sanctified with Dynamite", 0)
        quoted = Hit(
            Recording("Metal Blade Records", 'Powerwolf "Sanctified With Dynamite"', 266),
            "pw1",
            YtDlpAsset("https://soundcloud.com/example/pw"),
        )
        self.assertEqual(choose(pw, [quoted], pick_best=True), quoted)

    def test_soundcloud_skips_30s_previews(self):
        entries = [
            {"id": "1", "uploader": "Muse", "title": "Blockades", "duration": 30.0, "url": "https://a/1"},
            {
                "id": "2",
                "uploader": "User",
                "title": "Muse - Blockades",
                "duration": 231.2,
                "url": "https://a/2",
                "thumbnail": "https://i1.sndcdn.com/artworks-1-large.jpg",
            },
        ]
        with patch("muse.providers._ytdlp_flat_search", return_value=entries):
            hits = list(SoundCloud().search("Muse Blockades"))
        self.assertEqual([h.ref for h in hits], ["2"])
        self.assertIsInstance(hits[0].asset, YtDlpAsset)
        self.assertIn("-t500x500.jpg", hits[0].song.cover_url)

    def test_ytmusic_and_ytsearch_providers(self):
        ytm_row = {
            "title": "Blockades",
            "artists": [{"name": "Muse"}],
            "videoId": "0123456789A",
            "duration_seconds": 231,
            "album": {"name": "Simulation Theory"},
            "thumbnails": [{"url": "https://lh3.googleusercontent.com/abc=w120-h120-l90-rj"}],
        }
        with patch("muse.providers.YTMusic") as yt:
            yt.return_value.search.return_value = [ytm_row]
            hits = list(YouTubeMusic().search("Muse Blockades"))
        self.assertEqual(len(hits), 1)
        self.assertIsInstance(hits[0].asset, YtDlpAsset)
        self.assertIn("=w544-h544-l90-rj", hits[0].song.cover_url)

        yts_rows = [
            {"id": "short", "uploader": "A", "title": "B", "duration": 180, "url": "https://y/short"},
            {"id": "hour", "uploader": "A", "title": "Mix", "duration": 3600, "url": "https://y/mix"},
        ]
        with patch("muse.providers._ytdlp_flat_search", return_value=yts_rows):
            hits = list(YouTubeSearch().search("A B"))
        self.assertEqual([h.ref for h in hits], ["short"])

    def test_download_ytdlp_fmp4_duration_fallback_and_bot_check(self):
        from yt_dlp.utils import DownloadError

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)

            class FakeYDL:
                def __init__(self, opts):
                    self.tmpl = opts["outtmpl"]

                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    return False

                def extract_info(self, url, download=True):
                    out = Path(self.tmpl.replace("%(ext)s", "m4a"))
                    out.write_bytes(b"fake-m4a-data")
                    return {"duration": 215.4, "thumbnail": "https://i1.sndcdn.com/art-large.jpg"}

            with (
                patch("muse.audio.yt_dlp.YoutubeDL", FakeYDL),
                patch("muse.audio.audio_info", return_value={"duration": 0}),
            ):
                with download_ytdlp(root, YtDlpAsset("https://example.invalid/track"), 215) as staged:
                    self.assertEqual(staged.info["duration"], 215)
                    self.assertIn("-t500x500.jpg", staged.cover_url)

            class BotYDL(FakeYDL):
                def extract_info(self, url, download=True):
                    raise DownloadError("ERROR: [youtube] Sign in to confirm you're not a bot")

            with patch("muse.audio.yt_dlp.YoutubeDL", BotYDL):
                with self.assertRaises(Throttled) as ctx:
                    with download_ytdlp(root, YtDlpAsset("https://music.youtube.com/watch?v=12345678901"), 0):
                        pass
            self.assertEqual(ctx.exception.seconds, 300)
            self.assertIn("YTDLP_COOKIES", str(ctx.exception))


class TestCoversAndHybridCache(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)
        providers = Catalogue({"soundcloud": SoundCloud(), "youtube": YouTube()})
        settings = patch.multiple(app, DATA=self.root, PASSWORD=None, CLOUD=None, LIMIT=40000, catalogue=providers)
        settings.start()
        self.addCleanup(settings.stop)
        app.initialize()
        self.client = app.app.test_client()
        context = app.app.app_context()
        context.push()
        self.addCleanup(context.pop)

    def post(self, path, **json):
        r = self.client.post("/api/" + path, json=json, headers={"X-Wave": "1"})
        self.assertEqual(r.status_code, 200, r.data)
        return r.json

    def test_covers_upscale_download_extract_and_route(self):
        self.assertIn("=w544-h544-l90-rj", upscale_thumbnail("https://yt3.googleusercontent.com/x=w60-h60-l90-rj"))
        self.assertIn("-t500x500.jpg", upscale_thumbnail("https://i1.sndcdn.com/a-large.jpg"))
        self.assertEqual(self.client.get("/api/cover/1").status_code, 404)

        img_bytes = b"\xff\xd8\xff\xe0" + b"\x00" * 32
        with patch("muse.covers.requests.get") as get:
            resp = get.return_value.__enter__.return_value
            resp.status_code = 200
            resp.headers = {"Content-Type": "image/jpeg"}
            resp.iter_content.return_value = [img_bytes]
            saved = save_cover_url(self.root, 7, "https://i1.sndcdn.com/a-t500x500.jpg")
        self.assertIsNotNone(saved)
        self.assertEqual(cover_path(self.root, 7), saved)
        with self.client.get("/api/cover/7") as r:
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.data, img_bytes)
            self.assertIn("public", r.headers["Cache-Control"])

        # Embedded cover extraction via mocked mutagen object
        class FakeAPIC:
            mime = "image/png"
            data = b"\x89PNG\r\n\x1a\n" + b"0" * 16

        class FakeAudio:
            tags = {"APIC:": FakeAPIC()}
            pictures = []

        with patch("muse.covers.mutagen.File", return_value=FakeAudio()):
            emb = extract_embedded_cover(self.root, 7, self.root / "dummy.mp3")
        self.assertIsNotNone(emb)
        self.assertEqual(emb.suffix, ".png")
        self.assertEqual(cover_path(self.root, 7), emb)

    def test_hybrid_cache_eviction_and_like_promotion(self):
        self.post("import", text="A - One\nB - Two\nC - Three")
        cache = LibraryCache(app.db(), self.root, None, 35000)

        def make_staged(byte_len):
            data = wav().getvalue() + b"\x00" * max(0, byte_len - len(wav().getvalue()))
            tmp = self.root / f"tmp-{byte_len}.wav"
            tmp.write_bytes(data)
            return StagedAudio(tmp, f"files/hash-{byte_len}.wav", {"duration": 1})

        with app.db():
            p1 = cache.store_cached(1, make_staged(16500))
            app.db().execute("update tracks set path=? where id=1", (p1,))
            p2 = cache.store_cached(2, make_staged(16500))
            app.db().execute("update tracks set path=? where id=2", (p2,))
        self.assertEqual(p1, "cache/1.wav")
        self.assertEqual(p2, "cache/2.wav")

        # Promote track 1 via like -> moves to permanent files/
        self.post("event", id=1, action="like")
        t1_path = app.db().execute("select path from tracks where id=1").fetchone()[0]
        self.assertTrue(t1_path.startswith("files/"))
        self.assertTrue((self.root / t1_path).is_file())
        self.assertFalse((self.root / "cache/1.wav").exists())

        # Adding track 3 (> limit with track 2) evicts track 2 and clears its DB path
        with app.db():
            p3 = cache.store_cached(3, make_staged(20000))
            app.db().execute("update tracks set path=? where id=3", (p3,))
        self.assertFalse((self.root / "cache/2.wav").exists())
        self.assertEqual(app.db().execute("select path from tracks where id=2").fetchone()[0], "")
        self.assertTrue((self.root / t1_path).is_file())

    def test_prepare_ondemand_wave_and_prefetch(self):
        self.post("settings", permissions={"soundcloud": True})
        self.post("import", text="A - Song\nB - Next")
        self.assertTrue(self.client.get("/api/state").json["canDownload"])

        # On-demand wave includes tracks without local files
        rows = self.post("wave", cfg={"explore": 0, "spacing": 0}, audio=True, onDemand=True)["rows"]
        self.assertEqual(len(rows), 2)

        hit_a = Hit(Recording("A", "Song", 1), "r1", YtDlpAsset("https://sc/1", "https://i1.sndcdn.com/c-t500x500.jpg"))
        hit_b = Hit(Recording("B", "Next", 1), "r2", YtDlpAsset("https://sc/2"))

        def fake_dl(root, asset, duration):
            from contextlib import contextmanager

            @contextmanager
            def cm():
                tmp = root / "dl-tmp.wav"
                tmp.write_bytes(wav().getvalue())
                yield StagedAudio(tmp, f"files/{asset.url.rsplit('/', 1)[-1]}.wav", {"duration": 1}, asset.cover_url)

            return cm()

        with (
            patch.object(SoundCloud, "search", side_effect=[[hit_a], [hit_b]]),
            patch("muse.jobs.resolve_stream_info", return_value={
                "url": "https://cdn.example/a.m3u8",
                "ext": ".m4a",
                "protocol": "m3u8_native",
                "headers": {},
                "duration": 1,
                "cover_url": "",
                "album": "",
            }),
            patch("muse.stream.requests.get") as sget,
            patch("muse.jobs.download_ytdlp", side_effect=fake_dl),
            patch("muse.covers.save_cover_url", return_value=None),
        ):
            resp = sget.return_value.__enter__.return_value
            resp.status_code = 200
            resp.content = b"#EXTM3U\n#EXTINF:1,\nseg.m4s\n"
            prep = self.post("prepare/1", protect=[2])
            self.assertTrue(prep["ready"])
            st = streams.get(1)
            if st is not None:
                st.wait_done(timeout=5.0)
            self.assertTrue(self.client.get("/api/track/1").json["playable"])
            self.assertTrue(self.post("prefetch", current=1, queue=[2])["cached"])

        with self.client.get("/api/play/1") as r:
            self.assertEqual(r.status_code, 200)
        with self.client.get("/api/play/2") as r:
            self.assertEqual(r.status_code, 200)


class TestStreamingHistoryAndGlobalSearch(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)
        providers = Catalogue(
            {"soundcloud": SoundCloud(), "ytmusic": YouTubeMusic(), "youtube": YouTube()}
        )
        settings = patch.multiple(
            app, DATA=self.root, PASSWORD=None, CLOUD=None, LIMIT=100000, catalogue=providers
        )
        settings.start()
        self.addCleanup(settings.stop)
        app.initialize()
        self.client = app.app.test_client()
        context = app.app.app_context()
        context.push()
        self.addCleanup(context.pop)

    def post(self, path, **json):
        r = self.client.post("/api/" + path, json=json, headers={"X-Wave": "1"})
        self.assertEqual(r.status_code, 200, r.data)
        return r.json

    def test_rank_candidates_and_drm_fallback(self):
        self.post("settings", permissions={"soundcloud": True})
        self.post("import", text="Artist - Song")
        first = Hit(Recording("Artist", "Song", 200), "drm1", YtDlpAsset("https://sc/drm"))
        second = Hit(Recording("User", "Artist - Song", 201), "ok2", YtDlpAsset("https://sc/ok"))
        ranked = rank_candidates(Recording("Artist", "Song", 0), [first, second], limit=4)
        self.assertEqual([h.ref for h in ranked], ["drm1", "ok2"])

        def fake_resolve(asset):
            if asset.url.endswith("drm"):
                raise ProviderError("Запись защищена DRM")
            return {
                "url": "https://cdn.example/manifest.m3u8",
                "ext": ".m4a",
                "protocol": "m3u8_native",
                "headers": {},
                "duration": 201,
                "cover_url": "",
                "album": "",
            }

        class FakeResp:
            def __init__(self, content, status_code=200):
                self.content = content
                self.status_code = status_code

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        manifest = b"#EXTM3U\n#EXT-X-MAP:URI=\"init.mp4\"\n#EXTINF:10,\nseg0.m4s\n#EXTINF:10,\nseg1.m4s\n"
        init_bytes = b"INIT" * 10
        seg0_bytes = b"SEG0" * 10
        seg1_bytes = b"SEG1" * 10

        def fake_get(url, headers=None, timeout=None):
            if url.endswith("manifest.m3u8"):
                return FakeResp(manifest)
            if url.endswith("init.mp4"):
                return FakeResp(init_bytes)
            if url.endswith("seg0.m4s"):
                return FakeResp(seg0_bytes)
            return FakeResp(seg1_bytes)

        with (
            patch.object(SoundCloud, "search", return_value=[first, second]),
            patch("muse.jobs.resolve_stream_info", side_effect=fake_resolve),
            patch("muse.stream.requests.get", side_effect=fake_get),
        ):
            prep = self.post("prepare/1")
            self.assertTrue(prep["ready"])
            # Wait for background completion and verify storage transitions cleanly.
            st = streams.get(1)
            if st is not None:
                st.wait_done(timeout=5.0)

        with self.client.get("/api/play/1") as r:
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.data, init_bytes + seg0_bytes + seg1_bytes)
        t = self.client.get("/api/track/1").json
        self.assertEqual(t["storage"], "cache")
        self.assertEqual(t["origin"], "soundcloud")

    def test_active_stream_serves_before_completion(self):
        import threading

        gate = threading.Event()
        manifest = b"#EXTM3U\n#EXTINF:5,\nseg0.m4s\n#EXTINF:5,\nseg1.m4s\n"

        class FakeResp:
            def __init__(self, content):
                self.content = content
                self.status_code = 200

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def fake_get(url, headers=None, timeout=None):
            if url.endswith("manifest.m3u8"):
                return FakeResp(manifest)
            if url.endswith("seg0.m4s"):
                return FakeResp(b"FIRST-PART")
            gate.wait(timeout=5.0)
            return FakeResp(b"-SECOND-PART")

        completed = []
        info = {
            "url": "https://cdn.example/manifest.m3u8",
            "ext": ".m4a",
            "protocol": "m3u8_native",
            "headers": {},
            "duration": 10,
            "cover_url": "",
            "album": "",
        }
        stream = ActiveStream(
            99,
            self.root,
            info,
            "soundcloud",
            lambda s, staged: completed.append(staged.temp.read_bytes()),
            lambda s: streams.unregister(99, s),
        )
        streams.register(99, stream)
        with patch("muse.stream.requests.get", side_effect=fake_get):
            stream.start()
            self.assertTrue(stream.wait_ready(timeout=5.0))
            self.assertFalse(stream.done)
            it = stream.iter_bytes()
            first_chunk = next(it)
            self.assertEqual(first_chunk, b"FIRST-PART")
            gate.set()
            rest = b"".join(it)
            self.assertEqual(rest, b"-SECOND-PART")
            stream.wait_done(timeout=5.0)
        self.assertEqual(completed, [b"FIRST-PART-SECOND-PART"])
        self.assertFalse(streams.is_streaming(99))

    def test_history_and_storage_indicators(self):
        self.post("import", text="A - First\nB - Second")
        t1 = self.client.get("/api/track/1").json
        self.assertEqual(t1["storage"], "none")
        self.client.post("/api/upload", data={"file": (wav(), "A - First.wav")}, headers={"X-Wave": "1"})
        t1 = self.client.get("/api/track/1").json
        self.assertEqual(t1["storage"], "file")

        self.post("event", id=1, action="play", source={"type": "playlist", "name": "Mix"})
        self.post("event", id=1, action="finish", fraction=1.0)
        self.post("event", id=2, action="play", source={"type": "search", "name": "Search"})
        hist = self.client.get("/api/history").json
        self.assertEqual([row["track"]["id"] for row in hist["rows"]], [2, 1])
        self.assertEqual(hist["rows"][0]["action"], "play")
        self.assertEqual(hist["rows"][0]["source"], {"type": "search", "name": "Search"})
        self.assertEqual(hist["rows"][1]["action"], "finish")
        self.assertEqual(hist["rows"][1]["source"], {"type": "playlist", "name": "Mix"})
        self.assertEqual(self.client.get("/api/analysis").status_code, 200)

    def test_global_search_and_instant_play(self):
        self.post("settings", permissions={"soundcloud": True, "ytmusic": True})
        self.post("import", text="Muse - Blockades")
        sc_hit = Hit(
            Recording("Muse", "Blockades", 231),
            "sc-1",
            YtDlpAsset("https://sc/blockades"),
        )
        ytm_hit = Hit(
            Recording("Muse", "Blockades", 231, "Simulation Theory", "https://lh3.googleusercontent.com/cov"),
            "ytm-1",
            YtDlpAsset("https://music.youtube.com/watch?v=12345678901"),
        )
        extra_hit = Hit(
            Recording("Muse", "Hysteria", 227, "Absolution"),
            "ytm-2",
            YtDlpAsset("https://music.youtube.com/watch?v=23456789012"),
        )
        with (
            patch.object(SoundCloud, "search", return_value=[sc_hit]),
            patch.object(YouTubeMusic, "search", return_value=[ytm_hit, extra_hit]),
        ):
            res = self.post("sources/search", source="all", query="Muse")
        self.assertEqual(len(res["rows"]), 2)
        blockades = res["rows"][0]
        self.assertEqual(blockades["source"], "soundcloud")
        self.assertEqual(blockades["album"], "Simulation Theory")
        self.assertEqual(blockades["inLibrary"], 1)
        hysteria = res["rows"][1]
        self.assertIsNone(hysteria["inLibrary"])

        with (
            patch("muse.jobs.resolve_stream_info") as resolve,
            patch("muse.stream.requests.get") as get,
            patch("muse.covers.save_cover_url", return_value=None),
        ):
            resolve.return_value = {
                "url": "https://cdn.example/h.m3u8",
                "ext": ".m4a",
                "protocol": "m3u8_native",
                "headers": {},
                "duration": 227,
                "cover_url": "",
                "album": "Absolution",
            }
            resp = get.return_value.__enter__.return_value
            resp.status_code = 200
            resp.content = b"#EXTM3U\n#EXTINF:5,\nseg.m4s\n"
            play_res = self.post("sources/play", token=blockades["token"])
        self.assertTrue(play_res["ready"])
        self.assertEqual(play_res["id"], 1)
        st = streams.get(1)
        if st is not None:
            st.wait_done(timeout=5.0)

    def test_online_like_and_unlike(self):
        self.post("settings", permissions={"soundcloud": True})
        hit = Hit(
            Recording("Muse", "New Born", 363, "Origin of Symmetry"),
            "sc-nb",
            YtDlpAsset("https://sc/new-born"),
        )
        with patch.object(SoundCloud, "search", return_value=[hit]):
            row = self.post("sources/search", source="all", query="Muse New Born")["rows"][0]
        self.assertFalse(row["liked"])
        self.assertIsNone(row["inLibrary"])

        liked_res = self.post("sources/like", token=row["token"])
        self.assertEqual(liked_res["queued"], 1)
        self.assertEqual(liked_res["track"]["liked"], 1)
        self.assertEqual(app.jobs().summary(), {"pending": 1})

        with patch.object(SoundCloud, "search", return_value=[hit]):
            again = self.post("sources/search", source="all", query="Muse New Born")["rows"][0]
        self.assertTrue(again["liked"])
        self.assertEqual(again["inLibrary"], liked_res["id"])

        unliked = self.post("sources/like", token=row["token"], unlike=True)
        self.assertEqual(unliked["track"]["liked"], 0)
        self.assertEqual(unliked["queued"], 0)

    def test_download_entire_playlist_without_cap(self):
        self.post("settings", permissions={"soundcloud": True})
        lines = [f"Artist{i} - Song{i}" for i in range(110)]
        pid = self.post("import", text="\n".join(lines), name="Big List")["pid"]
        self.post("import", text="Other - Outside")
        self.post("event", id=5, action="dislike")
        self.client.post("/api/upload", data={"file": (wav(), "Artist1 - Song1.wav")}, headers={"X-Wave": "1"})

        res = self.post("sources/jobs", list=pid)
        self.assertEqual(res["queued"], 108)
        self.assertEqual(app.jobs().summary(), {"pending": 108})



