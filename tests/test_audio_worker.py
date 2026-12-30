"""Unit tests for Muse RecSys v2 Audio Feature Worker & Kaggle Deployment Kit.

Runs in pure Python stdlib (.venv) with generated temp WAV files and mocked
rclone / HTTP / CLAP integrations (no network, no torch/numpy, no real DB).
"""

from __future__ import annotations

import base64
import http.server
import importlib.util
import json
import math
import py_compile
import sqlite3
import struct
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import wave
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
WORKER_PATH = ROOT / "worker" / "audio_worker.py"
KAGGLE_META_PATH = ROOT / "kaggle_worker" / "kernel-metadata.json"
KAGGLE_RUN_PATH = ROOT / "kaggle_worker" / "run_muse_gpu.py"
WORKFLOW_PATH = ROOT / ".github" / "workflows" / "kaggle-audio-worker.yml"
REQS_GPU_PATH = ROOT / "worker" / "requirements-gpu.txt"
README_WORKER_PATH = ROOT / "worker" / "README.md"


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


aw = _load_module("muse_audio_worker_mod", WORKER_PATH)
kg = _load_module("muse_kaggle_run_mod", KAGGLE_RUN_PATH)


def generate_wav(
    path: Path,
    *,
    duration: float = 2.5,
    sr: int = 16000,
    freq: float = 440.0,
    amp: float = 0.5,
    bpm: float = 120.0,
    noise_level: float = 0.0,
    channels: int = 1,
) -> Path:
    """Generate a deterministic PCM-16 WAV file using only Python stdlib."""
    n_frames = int(duration * sr)
    beat_hz = bpm / 60.0 if bpm > 0 else 0.0
    frames = bytearray()
    seed = 1234567
    for i in range(n_frames):
        t = i / float(sr)
        env = 0.55 + 0.45 * max(0.0, math.sin(2.0 * math.pi * beat_hz * t)) if beat_hz else 1.0
        s = amp * env * (
            0.7 * math.sin(2.0 * math.pi * freq * t)
            + 0.3 * math.sin(2.0 * math.pi * (freq * 2.0) * t)
        )
        if noise_level > 0.0:
            # Deterministic LCG noise
            seed = (1103515245 * seed + 12345) & 0x7FFFFFFF
            n_val = (seed / 0x7FFFFFFF) * 2.0 - 1.0
            s += noise_level * env * n_val
        s = max(-0.99, min(0.99, s))
        sample_i16 = int(s * 32767.0)
        packed = struct.pack("<h", sample_i16)
        frames.extend(packed * channels)

    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(bytes(frames))
    return path


class _MockClapExtractor(aw.ClapExtractor):
    """Offline mock CLAP extractor producing deterministic 512-d unit vectors."""

    def __init__(self) -> None:
        super().__init__(device="cpu", model_id="laion/larger_clap_music_and_speech")

    def is_available(self) -> bool:
        return True

    def _ensure_loaded(self) -> None:
        return None

    def encode_text(self, text: str) -> list[float]:
        # Deterministic 512-d unit vector from text
        return aw.fallback_text_encode(text, dim=512)

    def extract(self, audio_path: Path, track: dict) -> dict:
        key = f"{track.get('artist', '')}|{track.get('title', '')}|{audio_path.name}"
        vec = aw.fallback_text_encode(key, dim=512)
        return {
            "model": "clap",
            "vector": vec,
            "mood_vec": [0.82, 0.12, 0.35, 0.10, 0.88, 0.42, 0.65],
            "energy": 0.88,
            "valence": 0.42,
            "vocals": "Мужской",
            "tags": [
                {"tag": "metal", "weight": 0.91},
                {"tag": "rock", "weight": 0.78},
            ],
        }


class TestDspExtractorContract(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.ext = aw.DspFallbackExtractor()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_dsp_contract_and_determinism(self) -> None:
        wav_path = generate_wav(
            self.tmp / "energetic.wav",
            duration=2.5,
            freq=880.0,
            amp=0.8,
            bpm=140.0,
            noise_level=0.15,
            channels=2,
        )
        r1 = aw.merge_extractor_outputs(
            {"tid": 7, "artist": "Metallica", "title": "Fuel"},
            {"dsp": self.ext.extract(wav_path, {})},
        )
        r2 = aw.merge_extractor_outputs(
            {"tid": 7, "artist": "Metallica", "title": "Fuel"},
            {"dsp": self.ext.extract(wav_path, {})},
        )

        # Deterministic fixed 64-d vector (unit norm, no batch hash)
        self.assertEqual(r1["model"], "dsp")
        self.assertEqual(len(r1["vector"]), 64)
        self.assertEqual(r1["vector"], r2["vector"])
        norm = math.sqrt(sum(x * x for x in r1["vector"]))
        self.assertAlmostEqual(norm, 1.0, places=3)

        # Exact 7-axis mood_vec in [0, 1]
        self.assertEqual(len(r1["mood_vec"]), 7)
        for v in r1["mood_vec"]:
            self.assertTrue(math.isfinite(v))
            self.assertGreaterEqual(v, 0.0)
            self.assertLessEqual(v, 1.0)

        self.assertGreaterEqual(r1["energy"], 0.0)
        self.assertLessEqual(r1["energy"], 1.0)
        self.assertGreaterEqual(r1["valence"], 0.0)
        self.assertLessEqual(r1["valence"], 1.0)
        self.assertEqual(r1["mood_vec"][4], r1["energy"])
        self.assertEqual(r1["mood_vec"][5], r1["valence"])
        self.assertIsInstance(r1["bpm"], int)
        self.assertGreaterEqual(r1["bpm"], 60)
        self.assertLessEqual(r1["bpm"], 200)
        self.assertAlmostEqual(r1["mood_vec"][6], aw.bpm_to_norm(r1["bpm"]), places=4)
        self.assertIn(r1["vocals"], aw.VALID_VOCALS)
        self.assertIsInstance(r1["tags"], list)
        self.assertTrue(len(r1["tags"]) >= 1)
        for t in r1["tags"]:
            self.assertIn("tag", t)
            self.assertIn("weight", t)
            self.assertGreaterEqual(t["weight"], 0.0)
            self.assertLessEqual(t["weight"], 1.0)

    def test_loud_bright_track_scores_higher_energy_than_quiet_calm(self) -> None:
        loud = generate_wav(
            self.tmp / "loud.wav",
            duration=2.5,
            freq=1200.0,
            amp=0.85,
            bpm=150.0,
            noise_level=0.25,
        )
        calm = generate_wav(
            self.tmp / "calm.wav",
            duration=2.5,
            freq=180.0,
            amp=0.06,
            bpm=70.0,
            noise_level=0.0,
        )
        out_loud = self.ext.extract(loud, {})
        out_calm = self.ext.extract(calm, {})
        self.assertGreater(out_loud["energy"], out_calm["energy"])
        self.assertGreater(out_calm["mood_vec"][3], out_loud["mood_vec"][3])  # relaxed

    def test_compute_map_pca_and_clusters(self) -> None:
        specs = [
            ("a1.wav", 180.0, 0.08, 70.0, 0.0),
            ("a2.wav", 240.0, 0.12, 80.0, 0.0),
            ("a3.wav", 520.0, 0.45, 115.0, 0.05),
            ("a4.wav", 900.0, 0.70, 138.0, 0.15),
            ("a5.wav", 1400.0, 0.85, 160.0, 0.25),
        ]
        recs = []
        for idx, (fname, freq, amp, bpm, noise) in enumerate(specs, 1):
            w = generate_wav(self.tmp / fname, duration=1.5, freq=freq, amp=amp, bpm=bpm, noise_level=noise)
            recs.append(
                aw.merge_extractor_outputs(
                    {"tid": idx, "artist": f"Artist {idx}", "title": f"Song {idx}"},
                    {"dsp": self.ext.extract(w, {})},
                )
            )

        aw.compute_2d_map_and_clusters(recs)
        for rec in recs:
            self.assertGreaterEqual(rec["map_x"], -1.0)
            self.assertLessEqual(rec["map_x"], 1.0)
            self.assertGreaterEqual(rec["map_y"], -1.0)
            self.assertLessEqual(rec["map_y"], 1.0)
            self.assertIsInstance(rec["cluster_id"], int)
            self.assertGreaterEqual(rec["cluster_id"], 0)
            self.assertTrue(
                rec["map_model"].startswith("pca:") or rec["map_model"].startswith("umap:")
            )

        # Single-track edge case
        single = [dict(recs[0])]
        aw.compute_2d_map_and_clusters(single)
        self.assertEqual(single[0]["map_x"], 0.0)
        self.assertEqual(single[0]["map_y"], 0.0)
        self.assertEqual(single[0]["cluster_id"], 0)


class TestJsonlAndClapPresets(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_jsonl_track_and_clap_presets_header(self) -> None:
        wav_path = generate_wav(self.tmp / "track1.wav", duration=1.5)
        out_path = self.tmp / "features_delta.jsonl"

        tracks = [{"tid": 11, "artist": "Rammstein", "title": "Sonne", "path": str(wav_path)}]
        records, presets, stats = aw.run_pipeline(
            tracks,
            out_path,
            extractors=[_MockClapExtractor()],
            compute_map=True,
        )
        self.assertEqual(stats.processed, 1)
        self.assertTrue(stats.presets_written)
        self.assertIsNotNone(presets)
        self.assertEqual(len(records), 1)

        lines = out_path.read_text(encoding="utf-8").strip().splitlines()
        self.assertEqual(len(lines), 2)
        for line in lines:
            self.assertLess(len(line.encode("utf-8")), 256 * 1024)

        header = json.loads(lines[0])
        self.assertEqual(header["type"], "clap_presets")
        self.assertEqual(header["model"], "laion/larger_clap_music_and_speech")
        expected_ids = [
            "aggressive_metal",
            "epic_orchestral",
            "dark_rock",
            "sad_ballad",
            "night_chill",
            "workout_drive",
            "happy_upbeat",
            "acoustic_warm",
        ]
        got_ids = [p["id"] for p in header["presets"]]
        self.assertEqual(got_ids, expected_ids)
        for preset in header["presets"]:
            self.assertTrue(preset["name"])
            self.assertTrue(preset["prompt"])
            self.assertEqual(len(preset["vector"]), 512)

        track_line = json.loads(lines[1])
        self.assertEqual(track_line["tid"], 11)
        self.assertEqual(track_line["artist"], "Rammstein")
        self.assertEqual(track_line["title"], "Sonne")
        self.assertEqual(len(track_line["vector"]), 512)
        self.assertEqual(len(track_line["mood_vec"]), 7)
        self.assertEqual(track_line["vocals"], "Мужской")
        self.assertIn("map_x", track_line)
        self.assertIn("map_y", track_line)
        self.assertIn("cluster_id", track_line)
        self.assertIn("map_model", track_line)

        # End-to-end contract verification against muse.recsys_v2.ingest_feature_record
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        from muse.recsys_v2 import get_clap_presets, ingest_feature_record

        con = sqlite3.connect(":memory:")
        con.executescript(
            """
            create table tracks(
                id integer primary key,
                artist text not null,
                title text not null,
                key text unique,
                meta text default '{}',
                path text default '',
                stream text default '',
                origin text,
                liked integer default 0,
                disliked integer default 0,
                reported integer default 0,
                known integer default 0,
                last real default 0,
                skipped real default 0,
                fraction real default 0,
                plays integer default 0
            );
            create table settings(k text primary key, value text);
            """
        )
        kinds = []
        for raw_line in lines:
            _, kind = ingest_feature_record(con, json.loads(raw_line))
            kinds.append(kind)
        self.assertEqual(kinds, ["clap_presets", "track"])
        presets_loaded = get_clap_presets(con)
        self.assertEqual(len(presets_loaded), 8)
        self.assertTrue(all(p["has_vector"] for p in presets_loaded))
        emb_row = con.execute(
            "select dim, map_x, map_y, cluster_id from embeddings"
        ).fetchone()
        self.assertIsNotNone(emb_row)
        self.assertEqual(emb_row[0], 512)
        con.close()

    def test_cli_end_to_end_dsp(self) -> None:
        wav_path = generate_wav(self.tmp / "cli_song.wav", duration=1.5)
        manifest = self.tmp / "pending_audio.json"
        manifest.write_text(
            json.dumps([{"artist": "Deftones", "title": "Change", "path": str(wav_path)}]),
            encoding="utf-8",
        )
        out_path = self.tmp / "cli_out.jsonl"
        rc = aw.main(
            [
                "--manifest",
                str(manifest),
                "--out",
                str(out_path),
                "--device",
                "cpu",
                "--models",
                "dsp",
                "--compute-map",
            ]
        )
        self.assertEqual(rc, 0)
        lines = out_path.read_text(encoding="utf-8").strip().splitlines()
        self.assertEqual(len(lines), 1)
        row = json.loads(lines[0])
        self.assertEqual(row["artist"], "Deftones")
        self.assertEqual(len(row["mood_vec"]), 7)
        self.assertEqual(len(row["vector"]), 64)
        self.assertIn("map_x", row)

    def test_manifest_json_csv_and_temp_sqlite_db(self) -> None:
        wav1 = generate_wav(self.tmp / "s1.wav", duration=1.0)
        wav2 = generate_wav(self.tmp / "s2.wav", duration=1.0)

        # JSON manifest
        jm = self.tmp / "pending_audio.json"
        jm.write_text(
            json.dumps(
                [
                    {"tid": 1, "artist": "A", "title": "T1", "path": str(wav1), "gdrive_ref": ""},
                    {"tid": 2, "artist": "B", "title": "T2", "path": str(wav2), "gdrive_ref": ""},
                ]
            ),
            encoding="utf-8",
        )
        loaded_json = aw.load_manifest(manifest_path=jm, limit=1)
        self.assertEqual(len(loaded_json), 1)
        self.assertEqual(loaded_json[0]["tid"], 1)

        # CSV manifest
        cm = self.tmp / "audio.csv"
        cm.write_text(f"artist,title,path\nC,T3,{wav1}\n", encoding="utf-8")
        loaded_csv = aw.load_manifest(manifest_path=cm)
        self.assertEqual(len(loaded_csv), 1)
        self.assertEqual(loaded_csv[0]["artist"], "C")

        # Temp SQLite DB
        dbp = self.tmp / "temp_wave.db"
        con = sqlite3.connect(str(dbp))
        con.execute("create table tracks(id integer primary key, artist text, title text, path text)")
        con.execute("insert into tracks values (10, 'D', 'T4', ?)", (str(wav2),))
        con.execute("insert into tracks values (11, 'E', 'NoFile', '')")
        con.commit()
        con.close()

        loaded_db = aw.load_manifest(db_path=dbp)
        self.assertEqual(len(loaded_db), 1)
        self.assertEqual(loaded_db[0]["tid"], 10)
        loaded_db_all = aw.load_manifest(db_path=dbp, include_without_path=True)
        self.assertEqual(len(loaded_db_all), 2)


class TestMockedRcloneAndPreviews(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_gdrive_batch_fetch_cleanup_and_upload(self) -> None:
        source_wav = generate_wav(self.tmp / "remote_src.wav", duration=1.5)
        out_path = self.tmp / "features_delta.jsonl"
        rclone_calls: list[list[str]] = []
        downloaded_temp_paths: list[Path] = []

        def fake_subprocess_run(cmd, **kwargs):
            rclone_calls.append(list(cmd))
            src, dst = cmd[-2], cmd[-1]
            if src.startswith("gdrive:"):
                dst_path = Path(dst)
                dst_path.write_bytes(source_wav.read_bytes())
                downloaded_temp_paths.append(dst_path)
            return mock.MagicMock(returncode=0, stdout="", stderr="")

        tracks = [
            {
                "tid": 42,
                "artist": "Linkin Park",
                "title": "Numb",
                "path": "gdrive/abcdef1234.wav",
                "gdrive_ref": "gdrive/abcdef1234.wav",
            }
        ]
        with mock.patch("subprocess.run", side_effect=fake_subprocess_run):
            records, _, stats = aw.run_pipeline(
                tracks,
                out_path,
                extractors=[aw.DspFallbackExtractor()],
                gdrive_remote="gdrive:muse/audio",
                rclone_conf=self.tmp / "rclone.conf",
                compute_map=True,
            )

        self.assertEqual(stats.processed, 1)
        self.assertTrue(stats.uploaded)
        self.assertEqual(len(records), 1)
        self.assertEqual(len(rclone_calls), 2)
        # 1st call: download audio from GDrive
        self.assertEqual(rclone_calls[0][0:2], ["rclone", "copyto"])
        self.assertIn("--config", rclone_calls[0])
        self.assertEqual(rclone_calls[0][-2], "gdrive:muse/audio/abcdef1234.wav")
        # Temp downloaded file must be cleaned up after batch finishes
        self.assertEqual(len(downloaded_temp_paths), 1)
        self.assertFalse(downloaded_temp_paths[0].exists())
        # 2nd call: upload features_delta.jsonl to sibling meta/
        self.assertEqual(rclone_calls[1][-2], str(out_path))
        self.assertEqual(rclone_calls[1][-1], "gdrive:muse/meta/features_delta.jsonl")

    def test_preview_url_parsers(self) -> None:
        deezer_payload = {
            "data": [
                {
                    "title": "Wrong Song",
                    "artist": {"name": "Other"},
                    "preview": "https://cdn.deezer.com/wrong.mp3",
                },
                {
                    "title": "In The End",
                    "artist": {"name": "Linkin Park"},
                    "preview": "https://cdn.deezer.com/in-the-end.mp3",
                },
            ]
        }
        self.assertEqual(
            aw.parse_deezer_preview_response(deezer_payload, "Linkin Park", "In The End"),
            "https://cdn.deezer.com/in-the-end.mp3",
        )
        self.assertIsNone(aw.parse_deezer_preview_response({"data": []}, "A", "B"))

        itunes_payload = {
            "results": [
                {
                    "artistName": "Hans Zimmer",
                    "trackName": "Time",
                    "previewUrl": "https://audio-ssl.itunes.apple.com/time.m4a",
                }
            ]
        }
        self.assertEqual(
            aw.parse_itunes_preview_response(itunes_payload, "Hans Zimmer", "Time"),
            "https://audio-ssl.itunes.apple.com/time.m4a",
        )

    def test_previews_fallback_pipeline(self) -> None:
        preview_wav = generate_wav(self.tmp / "preview.wav", duration=1.5)
        out_path = self.tmp / "preview_out.jsonl"

        def fake_download(url: str, temp_dir: Path, stem: str, timeout: int = 20) -> Path:
            dst = temp_dir / f"{stem}.wav"
            dst.write_bytes(preview_wav.read_bytes())
            return dst

        with (
            mock.patch.object(aw, "find_preview_url", return_value="https://example.test/p.wav"),
            mock.patch.object(aw, "download_preview_to_dir", side_effect=fake_download),
        ):
            records, _, stats = aw.run_pipeline(
                [{"tid": 5, "artist": "Muse", "title": "Uprising", "path": ""}],
                out_path,
                extractors=[aw.DspFallbackExtractor()],
                use_previews=True,
            )
        self.assertEqual(stats.processed, 1)
        self.assertEqual(len(records), 1)
        self.assertTrue(out_path.is_file())


class TestHttpPushAndVibeServer(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_push_features_to_muse_with_auth_and_x_wave(self) -> None:
        received: dict = {}

        class MockMuseHandler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                if self.headers.get("X-Wave") != "1":
                    self.send_response(403)
                    self.end_headers()
                    return
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length)
                if self.path == "/api/login":
                    data = json.loads(body.decode("utf-8"))
                    if data.get("password") != "secret123":
                        self.send_response(401)
                        self.end_headers()
                        return
                    received["logged_in"] = True
                    self.send_response(200)
                    self.send_header("Set-Cookie", "session=ok-token; Path=/")
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(b'{"ok":true}')
                elif self.path == "/api/features":
                    if "session=ok-token" not in (self.headers.get("Cookie") or ""):
                        self.send_response(401)
                        self.end_headers()
                        return
                    received["upload_body"] = body.decode("utf-8", errors="replace")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(b'{"count":1}')
                else:
                    self.send_response(404)
                    self.end_headers()

            def log_message(self, *args):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), MockMuseHandler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            jsonl = self.tmp / "features_delta.jsonl"
            jsonl.write_text('{"artist":"A","title":"B","model":"dsp"}\n', encoding="utf-8")
            resp = aw.push_features_to_muse(
                jsonl,
                f"http://127.0.0.1:{port}/api/features",
                password="secret123",
            )
            self.assertEqual(resp, {"count": 1})
            self.assertTrue(received.get("logged_in"))
            self.assertIn('"artist":"A"', received.get("upload_body", ""))
        finally:
            server.shutdown()
            server.server_close()

    def test_vibe_encoder_http_server(self) -> None:
        server = aw.create_vibe_server(
            "127.0.0.1",
            0,
            lambda txt: aw.fallback_text_encode(txt, dim=512),
            "mock-clap",
        )
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=5) as r:
                health = json.loads(r.read().decode("utf-8"))
                self.assertEqual(health, {"ok": True, "model": "mock-clap"})

            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/encode",
                data=json.dumps({"text": "агрессивный метал"}).encode("utf-8"),
                method="POST",
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=5) as r:
                enc = json.loads(r.read().decode("utf-8"))
                self.assertEqual(enc["model"], "mock-clap")
                self.assertEqual(len(enc["vector"]), 512)

            bad_req = urllib.request.Request(
                f"http://127.0.0.1:{port}/encode",
                data=json.dumps({"text": ""}).encode("utf-8"),
                method="POST",
                headers={"Content-Type": "application/json"},
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(bad_req, timeout=5)
            self.assertEqual(ctx.exception.code, 400)
            ctx.exception.close()
        finally:
            server.shutdown()
            server.server_close()


class TestKaggleDeploymentKit(unittest.TestCase):
    def test_kaggle_kernel_metadata_json_valid(self) -> None:
        self.assertTrue(KAGGLE_META_PATH.is_file())
        meta = json.loads(KAGGLE_META_PATH.read_text(encoding="utf-8"))
        self.assertTrue(meta["enable_gpu"])
        self.assertTrue(meta["enable_internet"])
        self.assertTrue(meta["is_private"])
        self.assertEqual(meta["machine_shape"], "NvidiaTeslaT4")
        self.assertEqual(meta["code_file"], "run_muse_gpu.py")
        self.assertEqual(meta["language"], "python")
        self.assertEqual(meta["kernel_type"], "script")
        self.assertIn("/", meta["id"])

    def test_kaggle_entrypoint_compiles_and_helpers_work(self) -> None:
        py_compile.compile(str(KAGGLE_RUN_PATH), doraise=True)
        py_compile.compile(str(WORKER_PATH), doraise=True)

        plain = "[gdrive]\ntype = drive\ntoken = {}\n"
        self.assertEqual(kg.decode_rclone_conf(plain), plain)
        b64 = base64.b64encode(plain.encode("utf-8")).decode("ascii")
        self.assertEqual(kg.decode_rclone_conf(b64), plain)

        cands = kg.resolve_meta_candidates("gdrive:muse/audio", "pending_audio.json")
        self.assertEqual(
            cands,
            [
                "gdrive:muse/audio/_meta/pending_audio.json",
                "gdrive:muse/meta/pending_audio.json",
            ],
        )

    def test_kaggle_embedded_worker_bundle_and_extraction(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = Path(tmp_str)
            script_copy = tmp / "run_muse_gpu.py"
            script_copy.write_text(KAGGLE_RUN_PATH.read_text(encoding="utf-8"), encoding="utf-8")

            encoded_len = kg.bundle_worker_into_script(script_copy, WORKER_PATH)
            self.assertGreater(encoded_len, 100)
            py_compile.compile(str(script_copy), doraise=True)

            bundled_mod = _load_module("muse_kaggle_run_bundled_test", script_copy)
            self.assertTrue(bundled_mod.EMBEDDED_WORKER_GZ_B64)

            # Simulate Kaggle container where no sibling/repo audio_worker.py exists on disk
            extract_dir = tmp / "extracted"
            extract_dir.mkdir()
            materialized = bundled_mod.locate_worker_script(
                temp_dir=extract_dir,
                search_candidates=[],
            )
            self.assertTrue(materialized.is_file())
            self.assertEqual(materialized.read_bytes(), WORKER_PATH.read_bytes())

            # Empty payload + no disk candidates raises clear FileNotFoundError
            with self.assertRaises(FileNotFoundError):
                kg.locate_worker_script(
                    temp_dir=extract_dir,
                    search_candidates=[],
                    embedded_payload="",
                )

    def test_github_workflow_and_docs_valid(self) -> None:
        self.assertTrue(WORKFLOW_PATH.is_file())
        wf = WORKFLOW_PATH.read_text(encoding="utf-8")
        self.assertIn("0 3 */3 * *", wf)
        self.assertIn("workflow_dispatch", wf)
        self.assertIn("KAGGLE_USERNAME", wf)
        self.assertIn("KAGGLE_KEY", wf)
        self.assertIn("kaggle kernels push -p kaggle_worker", wf)
        self.assertIn("--bundle worker/audio_worker.py", wf)
        self.assertIn("EMBEDDED_WORKER_GZ_B64", wf)

        self.assertTrue(REQS_GPU_PATH.is_file())
        reqs = REQS_GPU_PATH.read_text(encoding="utf-8")
        self.assertIn("transformers", reqs)
        self.assertIn("torchaudio", reqs)
        self.assertIn("umap-learn", reqs)

        self.assertTrue(README_WORKER_PATH.is_file())
        readme = README_WORKER_PATH.read_text(encoding="utf-8")
        self.assertIn("rclone config", readme)
        self.assertIn("Kaggle Secrets", readme)
        self.assertIn("Ryzen 7 7840HS", readme)


if __name__ == "__main__":
    unittest.main()
