import hashlib
import json
import os
import sqlite3
import subprocess
import tempfile
import threading
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import MagicMock, patch

from library import SCHEMA, upsert
from muse.audio import StagedAudio
from muse.cache import LibraryCache
from muse.enricher import ensure_schema
from muse.gdrive import (
    GDriveStorage,
    export_pending_manifest,
    gdrive_status,
    prefetch_batch,
    process_gdrive,
    sync_features_from_gdrive,
)
from muse.network import Throttled


def _init_db() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute("pragma foreign_keys=on")
    con.executescript(SCHEMA)
    ensure_schema(con)
    return con


class TestGDriveStorage(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)

    def test_from_env_and_is_configured(self):
        with (
            patch.dict(
                os.environ,
                {
                    "GDRIVE_REMOTE": "gdrive:muse/audio/",
                    "GDRIVE_RCLONE_CONF": "/tmp/rclone.conf",
                    "GDRIVE_RCLONE_BIN": "rclone",
                },
                clear=False,
            ),
            patch("muse.gdrive.shutil.which", return_value="/usr/bin/rclone"),
        ):
            st = GDriveStorage.from_env()
            self.assertEqual(st.remote, "gdrive:muse/audio")
            self.assertEqual(st.config_path, "/tmp/rclone.conf")
            self.assertTrue(st.is_configured())

        with patch("muse.gdrive.shutil.which", return_value=None):
            st_missing = GDriveStorage(remote="gdrive:muse/audio")
            self.assertFalse(st_missing.is_configured())

        with patch("muse.gdrive.shutil.which", return_value="/usr/bin/rclone"):
            st_empty = GDriveStorage(remote="")
            self.assertFalse(st_empty.is_configured())

    def test_archive_file_and_fetch_to_cache(self):
        payload = b"FAKE-AUDIO-BYTES-12345"
        src = self.root / "sample.mp3"
        src.write_bytes(payload)
        expected_hash = hashlib.sha256(payload).hexdigest()

        calls = []

        def fake_run(cmd, check=False, timeout=None, capture_output=False):
            calls.append(cmd)
            if cmd[-2].startswith("gdrive:"):
                # Downloading into temp target
                Path(cmd[-1]).write_bytes(payload)
            return subprocess.CompletedProcess(cmd, 0, b"", b"")

        st = GDriveStorage(remote="gdrive:muse/audio", config_path="/etc/rclone.conf")
        with (
            patch("muse.gdrive.shutil.which", return_value="/usr/bin/rclone"),
            patch("muse.gdrive.subprocess.run", side_effect=fake_run),
        ):
            ref = st.archive_file(7, src)
            self.assertEqual(ref, f"gdrive/{expected_hash}.mp3")
            # Caller owns deletion; archive_file must preserve local_path
            self.assertTrue(src.is_file())
            self.assertEqual(
                calls[0],
                [
                    "rclone",
                    "--config",
                    "/etc/rclone.conf",
                    "copyto",
                    str(src),
                    f"gdrive:muse/audio/{expected_hash}.mp3",
                ],
            )

            target = self.root / "cache" / "7.mp3"
            out = st.fetch_to_cache(ref, target)
            self.assertEqual(out, target)
            self.assertEqual(target.read_bytes(), payload)

            with self.assertRaises(ValueError):
                st.fetch_to_cache("gdrive/../evil.mp3", target)

    def test_upload_and_download_meta_with_alt_fallback(self):
        meta_file = self.root / "pending_audio.json"
        meta_file.write_text("[]", encoding="utf-8")
        st = GDriveStorage(remote="gdrive:muse/audio")

        seen = []

        def fake_run(cmd, check=False, timeout=None, capture_output=False):
            seen.append(cmd)
            src_arg, dst_arg = cmd[-2], cmd[-1]
            # Fail primary _meta/, succeed on sibling meta/
            if src_arg == "gdrive:muse/audio/_meta/features_delta.jsonl":
                return subprocess.CompletedProcess(cmd, 1, b"", b"not found")
            if src_arg == "gdrive:muse/meta/features_delta.jsonl":
                Path(dst_arg).write_text('{"artist":"A","title":"B"}\n', encoding="utf-8")
                return subprocess.CompletedProcess(cmd, 0, b"", b"")
            return subprocess.CompletedProcess(cmd, 0, b"", b"")

        with (
            patch("muse.gdrive.shutil.which", return_value="/usr/bin/rclone"),
            patch("muse.gdrive.subprocess.run", side_effect=fake_run),
        ):
            self.assertTrue(st.upload_meta(meta_file, "pending_audio.json"))
            self.assertEqual(seen[0][-1], "gdrive:muse/audio/_meta/pending_audio.json")

            dl_target = self.root / "features_delta.jsonl"
            self.assertTrue(st.download_meta("features_delta.jsonl", dl_target))
            self.assertIn('"artist":"A"', dl_target.read_text(encoding="utf-8"))

        # Single-segment remote (e.g. gdrive:audio) also falls back to gdrive:meta/<file>
        st_single = GDriveStorage(remote="gdrive:audio")
        seen_single = []

        def fake_run_single(cmd, check=False, timeout=None, capture_output=False):
            seen_single.append(cmd)
            src_arg, dst_arg = cmd[-2], cmd[-1]
            if src_arg == "gdrive:audio/_meta/features_delta.jsonl":
                return subprocess.CompletedProcess(cmd, 1, b"", b"not found")
            if src_arg == "gdrive:meta/features_delta.jsonl":
                Path(dst_arg).write_text('{"artist":"Solo","title":"Track"}\n', encoding="utf-8")
                return subprocess.CompletedProcess(cmd, 0, b"", b"")
            return subprocess.CompletedProcess(cmd, 1, b"", b"unexpected")

        with (
            patch("muse.gdrive.shutil.which", return_value="/usr/bin/rclone"),
            patch("muse.gdrive.subprocess.run", side_effect=fake_run_single),
        ):
            dl_single = self.root / "features_single.jsonl"
            self.assertTrue(st_single.download_meta("features_delta.jsonl", dl_single))
            self.assertIn('"artist":"Solo"', dl_single.read_text(encoding="utf-8"))
            self.assertEqual(seen_single[1][-2], "gdrive:meta/features_delta.jsonl")


class TestGDrivePipelineAndCache(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)
        (self.root / "cache").mkdir()
        (self.root / "files").mkdir()
        self.db = _init_db()
        self.addCleanup(self.db.close)

    def test_export_pending_manifest_and_status(self):
        t1 = upsert(self.db, {"artist": "Muse", "title": "Blockades"}, "import", path="gdrive/abc.m4a")
        t2 = upsert(self.db, {"artist": "Muse", "title": "Hysteria"}, "import", path="cache/2.m4a")
        t3 = upsert(self.db, {"artist": "Muse", "title": "Done"}, "import", path="files/done.m4a")
        upsert(self.db, {"artist": "Muse", "title": "NoAudio"}, "import", path="")
        # Mark t3 as already having audio_at and embedding
        self.db.execute("insert into enrich_state(tid, audio_at) values(?, ?)", (t3, 12345.0))
        self.db.execute(
            "insert into embeddings(tid, model, dim, updated) values(?, 'clap', 4, 1.0)", (t3,)
        )
        self.db.commit()

        storage = GDriveStorage(remote="gdrive:muse/audio")
        with (
            patch("muse.gdrive.shutil.which", return_value="/usr/bin/rclone"),
            patch.object(storage, "upload_meta", return_value=True) as mock_up,
        ):
            res = export_pending_manifest(self.db, self.root, storage)
            st = gdrive_status(self.db, storage)

        self.assertEqual(res["pending"], 2)
        self.assertTrue(res["uploaded"])
        mock_up.assert_called_once()
        manifest = json.loads(Path(res["path"]).read_text(encoding="utf-8"))
        by_tid = {item["tid"]: item for item in manifest}
        self.assertEqual(set(by_tid), {t1, t2})
        self.assertEqual(by_tid[t1]["gdrive_ref"], "gdrive/abc.m4a")
        self.assertEqual(by_tid[t2]["gdrive_ref"], "")

        self.assertEqual(st["configured"], True)
        self.assertEqual(st["archived_tracks"], 1)
        self.assertEqual(st["local_cache_tracks"], 1)
        self.assertEqual(st["pending_audio_features"], 2)
        self.assertEqual(st["daily_prefetched"], 0)
        self.assertIn("daily_limit", st)
        self.assertIn("target_pool", st)
        self.assertIn("last_sync", st)

    def test_sync_features_from_gdrive_dedupes_by_hash(self):
        jsonl = "\n".join(
            [
                json.dumps({"type": "clap_presets", "model": "clap", "presets": []}),
                json.dumps({"artist": "Muse", "title": "Blockades", "energy": 0.9}),
                json.dumps({"artist": "Muse", "title": "Hysteria", "energy": 0.85}),
            ]
        )
        storage = GDriveStorage(remote="gdrive:muse/audio")

        def fake_dl(name, local_path):
            Path(local_path).write_text(jsonl, encoding="utf-8")
            return True

        ingested = []

        def fake_ingest(db, data):
            ingested.append(data)
            if data.get("type") == "clap_presets":
                return None, "clap_presets"
            return len(ingested), "track"

        with (
            patch("muse.gdrive.shutil.which", return_value="/usr/bin/rclone"),
            patch.object(storage, "download_meta", side_effect=fake_dl),
            patch("muse.recsys_v2.ingest_feature_record", side_effect=fake_ingest, create=True),
        ):
            r1 = sync_features_from_gdrive(self.db, self.root, storage)
            r2 = sync_features_from_gdrive(self.db, self.root, storage)

        self.assertEqual(r1, {"imported": 2, "presets": True, "skipped": False})
        self.assertEqual(r2, {"imported": 0, "presets": False, "skipped": True})
        self.assertEqual(len(ingested), 3)

    def test_prefetch_batch_prioritizes_respects_limits_and_throttling(self):
        t_low = upsert(self.db, {"artist": "A", "title": "Low"}, "import")
        t_high = upsert(self.db, {"artist": "B", "title": "High"}, "import")
        t_third = upsert(self.db, {"artist": "C", "title": "Third"}, "import")
        # Give t_high playlist membership & link connections
        self.db.execute("insert into lists(name) values('Mix')")
        pid = self.db.execute("select id from lists where name='Mix'").fetchone()[0]
        self.db.execute("insert into items(pid, tid) values(?, ?)", (pid, t_high))
        self.db.execute("insert into links(seed, candidate, strength) values(?, ?, 0.9)", (t_low, t_high))
        self.db.commit()

        order = []

        class FakeJobs:
            def can_download(self):
                return True

            def ensure(self, tid):
                order.append(tid)
                if tid == t_third:
                    raise Throttled(60)
                f = self.root / "cache" / f"{tid}.wav"
                f.write_bytes(b"RIFF" + bytes([tid]) * 20)
                with self.db:
                    self.db.execute("update tracks set path=? where id=?", (f"cache/{tid}.wav", tid))
                return True

        fake_jobs = FakeJobs()
        fake_jobs.root = self.root
        fake_jobs.db = self.db

        storage = GDriveStorage(remote="gdrive:muse/audio")
        with (
            patch.dict(os.environ, {"PREFETCH_DAILY_LIMIT": "2", "PREFETCH_TARGET_POOL": "100"}),
            patch("muse.gdrive.shutil.which", return_value="/usr/bin/rclone"),
            patch.object(storage, "archive_file", side_effect=lambda tid, p: f"gdrive/hash{tid}.wav"),
        ):
            res = prefetch_batch(self.db, self.root, lambda: fake_jobs, storage, limit=5)

        # t_high must be downloaded first due to playlist + link priority; daily cap stops at 2
        self.assertEqual(order[0], t_high)
        self.assertEqual(res["downloaded"], 2)
        self.assertEqual(res["archived"], 2)
        self.assertEqual(res["daily_used"], 2)
        self.assertEqual(res["daily_limit"], 2)
        p_high = self.db.execute("select path from tracks where id=?", (t_high,)).fetchone()[0]
        self.assertEqual(p_high, f"gdrive/hash{t_high}.wav")

        # Calling again on the same day respects daily cap (0 attempted)
        with patch.dict(os.environ, {"PREFETCH_DAILY_LIMIT": "2", "PREFETCH_TARGET_POOL": "100"}):
            res2 = prefetch_batch(self.db, self.root, lambda: fake_jobs, None, limit=5)
        self.assertEqual(res2["attempted"], 0)
        self.assertEqual(res2["downloaded"], 0)

    def test_prefetch_stops_cleanly_on_throttled(self):
        t1 = upsert(self.db, {"artist": "A", "title": "One"}, "import")
        upsert(self.db, {"artist": "B", "title": "Two"}, "import")
        self.db.commit()

        jobs = MagicMock()
        jobs.can_download.return_value = True
        jobs.ensure.side_effect = Throttled(30)

        with self.assertLogs("muse.gdrive", level="WARNING"):
            res = prefetch_batch(self.db, self.root, lambda: jobs, None, limit=5)
        self.assertEqual(res["attempted"], 1)
        self.assertEqual(res["downloaded"], 0)
        self.assertEqual(jobs.ensure.call_count, 1)
        self.assertEqual(t1, 1)

    def test_cache_eviction_archives_to_gdrive_and_resolve_fetches_back(self):
        t1 = upsert(self.db, {"artist": "A", "title": "One"}, "import")
        t2 = upsert(self.db, {"artist": "B", "title": "Two"}, "import")
        self.db.commit()

        remote_store: dict[str, bytes] = {}
        storage = GDriveStorage(remote="gdrive:muse/audio")

        def fake_archive(tid, local_path):
            data = Path(local_path).read_bytes()
            ref = f"gdrive/{hashlib.sha256(data).hexdigest()}{Path(local_path).suffix}"
            remote_store[ref] = data
            return ref

        def fake_fetch(ref, target_path):
            Path(target_path).write_bytes(remote_store[ref])
            return Path(target_path)

        cache = LibraryCache(self.db, self.root, None, limit=25000, gdrive=storage)

        def make_staged(name: str, byte_len: int) -> StagedAudio:
            tmp = self.root / f"tmp-{name}.wav"
            tmp.write_bytes(name.encode() * (byte_len // len(name) + 1))
            return StagedAudio(tmp, f"files/{name}.wav", {"duration": 1})

        with (
            patch("muse.gdrive.shutil.which", return_value="/usr/bin/rclone"),
            patch.object(storage, "archive_file", side_effect=fake_archive) as mock_arch,
            patch.object(storage, "fetch_to_cache", side_effect=fake_fetch) as mock_fetch,
        ):
            p1 = cache.store_cached(t1, make_staged("one", 15000))
            with self.db:
                self.db.execute("update tracks set path=? where id=?", (p1, t1))
            # Storing t2 exceeds 25000 -> evicts t1 and archives it to GDrive!
            p2 = cache.store_cached(t2, make_staged("two", 15000))
            with self.db:
                self.db.execute("update tracks set path=? where id=?", (p2, t2))

            mock_arch.assert_called_once()
            self.assertFalse((self.root / "cache/1.wav").exists())
            archived_path = self.db.execute("select path from tracks where id=?", (t1,)).fetchone()[0]
            self.assertTrue(archived_path.startswith("gdrive/"))

            # Resolving t1 fetches from GDrive into cache/ (evicting t2 to GDrive)
            row_t1 = self.db.execute("select * from tracks where id=?", (t1,)).fetchone()
            resolved = cache.resolve(row_t1)
            self.assertEqual(resolved, self.root / "cache/1.wav")
            self.assertEqual(resolved.read_bytes(), remote_store[archived_path])
            self.assertEqual(mock_fetch.call_count, 1)

            # Second resolve hits warm local cache without re-downloading
            resolved_again = cache.resolve(row_t1)
            self.assertEqual(resolved_again, self.root / "cache/1.wav")
            self.assertEqual(mock_fetch.call_count, 1)

    def test_cache_eviction_survives_gdrive_archive_failure(self):
        t1 = upsert(self.db, {"artist": "A", "title": "One"}, "import")
        t2 = upsert(self.db, {"artist": "B", "title": "Two"}, "import")
        self.db.commit()

        storage = GDriveStorage(remote="gdrive:muse/audio")
        cache = LibraryCache(self.db, self.root, None, limit=25000, gdrive=storage)

        def make_staged(name: str, byte_len: int) -> StagedAudio:
            tmp = self.root / f"tmp-{name}.wav"
            tmp.write_bytes(b"X" * byte_len)
            return StagedAudio(tmp, f"files/{name}.wav", {"duration": 1})

        with (
            patch("muse.gdrive.shutil.which", return_value="/usr/bin/rclone"),
            patch.object(storage, "archive_file", side_effect=RuntimeError("network down")),
            self.assertLogs("muse.cache", level="WARNING"),
        ):
            p1 = cache.store_cached(t1, make_staged("one", 15000))
            with self.db:
                self.db.execute("update tracks set path=? where id=?", (p1, t1))
            p2 = cache.store_cached(t2, make_staged("two", 15000))
            with self.db:
                self.db.execute("update tracks set path=? where id=?", (p2, t2))

        self.assertFalse((self.root / "cache/1.wav").exists())
        self.assertEqual(self.db.execute("select path from tracks where id=?", (t1,)).fetchone()[0], "")

    def test_process_gdrive_daemon_cycle_and_stop(self):
        self.db.execute(
            "insert or replace into settings values('permissions', ?)",
            (json.dumps({"prefetch_pool": True}),),
        )
        self.db.commit()
        stop = threading.Event()
        calls = []

        @contextmanager
        def fake_ctx():
            yield

        def fake_prefetch(db, root, jobs_factory, storage, *, limit=20):
            calls.append(limit)
            stop.set()
            return {"downloaded": 0, "archived": 0}

        with (
            patch.dict(os.environ, {"GDRIVE_REMOTE": ""}),
            patch("muse.gdrive.prefetch_batch", side_effect=fake_prefetch),
        ):
            process_gdrive(
                fake_ctx,
                lambda: self.db,
                self.root,
                MagicMock,
                stop_event=stop,
                idle_sleep=0.01,
                active_sleep=0.01,
                prefetch_limit=3,
            )

        self.assertEqual(calls, [3])


if __name__ == "__main__":
    unittest.main()
