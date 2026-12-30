"""Google Drive rclone cold archive, feature sync, and nightly candidate pre-fetch pipeline."""

import datetime
import hashlib
import json
import logging
import os
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from engine import norm

from .enricher import ensure_schema
from .network import ProviderError, Throttled

log = logging.getLogger(__name__)

DEFAULT_DAILY_LIMIT = 500
DEFAULT_TARGET_POOL = 5000
_RCLONE_TIMEOUT = 180


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(64 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _has_table(db: sqlite3.Connection, name: str) -> bool:
    row = db.execute(
        "select 1 from sqlite_master where type='table' and name=?", (name,)
    ).fetchone()
    return row is not None


def _get_setting(db: sqlite3.Connection, key: str, default=None):
    if not _has_table(db, "settings"):
        return default
    row = db.execute("select value from settings where k=?", (key,)).fetchone()
    if not row:
        return default
    try:
        return json.loads(row[0])
    except (TypeError, ValueError):
        return default


def _put_setting(db: sqlite3.Connection, key: str, value) -> None:
    if not _has_table(db, "settings"):
        return
    raw = json.dumps(value)
    if db.in_transaction:
        db.execute("insert or replace into settings(k, value) values(?, ?)", (key, raw))
    else:
        with db:
            db.execute("insert or replace into settings(k, value) values(?, ?)", (key, raw))


def _env_int(name: str, default: int, *, minimum: int = 0) -> int:
    raw = os.getenv(name)
    if raw is None or not str(raw).strip():
        return default
    try:
        return max(minimum, int(str(raw).strip()))
    except ValueError:
        return default


def _daily_limit() -> int:
    return _env_int("PREFETCH_DAILY_LIMIT", DEFAULT_DAILY_LIMIT, minimum=0)


def _target_pool() -> int:
    return _env_int("PREFETCH_TARGET_POOL", DEFAULT_TARGET_POOL, minimum=0)


def _today_str() -> str:
    return datetime.date.today().isoformat()


def _get_daily_used(db: sqlite3.Connection) -> int:
    rec = _get_setting(db, "gdrive_prefetch_day", None)
    if isinstance(rec, dict) and rec.get("day") == _today_str():
        try:
            return max(0, int(rec.get("count", 0)))
        except (TypeError, ValueError):
            return 0
    return 0


def _set_daily_used(db: sqlite3.Connection, count: int) -> None:
    _put_setting(db, "gdrive_prefetch_day", {"day": _today_str(), "count": max(0, int(count))})


def _safe_filename(name: str) -> str:
    raw = str(name or "").strip()
    if not raw or raw in (".", "..") or "/" in raw or "\\" in raw or raw != Path(raw).name:
        raise ValueError("Invalid remote filename")
    return raw


class GDriveStorage:
    """Thin rclone CLI adapter for cold audio archiving and metadata sync on Google Drive."""

    def __init__(
        self,
        remote: str | None = None,
        rclone_bin: str = "rclone",
        config_path: str | None = None,
    ):
        self.remote = (remote or "").strip().rstrip("/")
        self.rclone_bin = (rclone_bin or "rclone").strip() or "rclone"
        self.config_path = (config_path or "").strip() or None

    @classmethod
    def from_env(cls) -> "GDriveStorage":
        return cls(
            remote=os.getenv("GDRIVE_REMOTE"),
            rclone_bin=os.getenv("GDRIVE_RCLONE_BIN", "rclone"),
            config_path=os.getenv("GDRIVE_RCLONE_CONF"),
        )

    def rclone_available(self) -> bool:
        return bool(shutil.which(self.rclone_bin))

    def is_configured(self) -> bool:
        return bool(self.remote) and self.rclone_available()

    def _base_cmd(self) -> list[str]:
        cmd = [self.rclone_bin]
        if self.config_path:
            cmd.extend(["--config", self.config_path])
        return cmd

    def _meta_path(self, name: str) -> str:
        safe = _safe_filename(name)
        return f"{self.remote}/_meta/{safe}"

    def _alt_meta_path(self, name: str) -> str | None:
        safe = _safe_filename(name)
        if ":" not in self.remote:
            return None
        head, tail = self.remote.split(":", 1)
        tail = tail.strip("/")
        if "/" not in tail:
            return f"{head}:meta/{safe}"
        parent = tail.rsplit("/", 1)[0]
        return f"{head}:{parent}/meta/{safe}"

    def archive_file(self, tid: int, local_path: Path) -> str:
        """Upload local_path to GDrive by content SHA-256 and return 'gdrive/<sha256><ext>'."""
        src = Path(local_path)
        if not self.is_configured():
            raise RuntimeError("GDriveStorage is not configured")
        if not src.is_file():
            raise FileNotFoundError(src)
        digest = _sha256_file(src)
        ext = src.suffix.lower()
        filename = f"{digest}{ext}"
        dest = f"{self.remote}/{filename}"
        subprocess.run(
            [*self._base_cmd(), "copyto", str(src), dest],
            check=True,
            timeout=_RCLONE_TIMEOUT,
            capture_output=True,
        )
        return f"gdrive/{filename}"

    def fetch_to_cache(self, gdrive_ref: str, target_path: Path) -> Path:
        """Download 'gdrive/<name>' atomically into target_path."""
        if not self.is_configured():
            raise FileNotFoundError("GDriveStorage is not configured")
        if not isinstance(gdrive_ref, str) or not gdrive_ref.startswith("gdrive/"):
            raise ValueError("Expected gdrive/ reference")
        rel = _safe_filename(gdrive_ref[7:])
        src = f"{self.remote}/{rel}"
        dst = Path(target_path)
        dst.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=dst.parent, prefix=".gdrive-", suffix=dst.suffix)
        os.close(fd)
        tmp = Path(tmp_name)
        try:
            subprocess.run(
                [*self._base_cmd(), "copyto", src, str(tmp)],
                check=True,
                timeout=_RCLONE_TIMEOUT,
                capture_output=True,
            )
            if not tmp.is_file():
                raise FileNotFoundError(f"rclone produced no file for {gdrive_ref}")
            tmp.replace(dst)
            return dst
        finally:
            tmp.unlink(missing_ok=True)

    def upload_meta(self, local_path: Path, name: str) -> bool:
        """Upload a metadata file (pending_audio.json, features_delta.jsonl) to GDrive _meta/."""
        src = Path(local_path)
        if not self.is_configured() or not src.is_file():
            return False
        dest = self._meta_path(name)
        try:
            subprocess.run(
                [*self._base_cmd(), "copyto", str(src), dest],
                check=True,
                timeout=120,
                capture_output=True,
            )
            return True
        except (subprocess.SubprocessError, OSError) as exc:
            log.warning("Failed to upload GDrive metadata %s: %s", name, exc)
            return False

    def download_meta(self, name: str, local_path: Path) -> bool:
        """Download a metadata file from GDrive _meta/ (falling back to sibling meta/)."""
        if not self.is_configured():
            return False
        dst = Path(local_path)
        dst.parent.mkdir(parents=True, exist_ok=True)
        candidates = [self._meta_path(name)]
        alt = self._alt_meta_path(name)
        if alt and alt not in candidates:
            candidates.append(alt)

        for remote_src in candidates:
            fd, tmp_name = tempfile.mkstemp(dir=dst.parent, prefix=".gmeta-", suffix=dst.suffix)
            os.close(fd)
            tmp = Path(tmp_name)
            try:
                proc = subprocess.run(
                    [*self._base_cmd(), "copyto", remote_src, str(tmp)],
                    check=False,
                    timeout=120,
                    capture_output=True,
                )
                if proc.returncode == 0 and tmp.is_file() and tmp.stat().st_size > 0:
                    tmp.replace(dst)
                    return True
            except (subprocess.SubprocessError, OSError) as exc:
                log.warning("Failed to download GDrive metadata %s from %s: %s", name, remote_src, exc)
            finally:
                tmp.unlink(missing_ok=True)
        return False


def _pending_audio_rows(db: sqlite3.Connection):
    has_state = _has_table(db, "enrich_state")
    has_emb = _has_table(db, "embeddings")
    if has_state and has_emb:
        return db.execute(
            """select t.id, t.artist, t.title, t.path
            from tracks t
            left join enrich_state e on e.tid = t.id
            left join embeddings em on em.tid = t.id
            where t.path != ''
              and not t.disliked and not t.reported
              and (coalesce(e.audio_at, 0) = 0 or em.tid is null)
            order by t.liked desc, t.plays desc, t.id desc"""
        ).fetchall()
    if has_state:
        return db.execute(
            """select t.id, t.artist, t.title, t.path
            from tracks t
            left join enrich_state e on e.tid = t.id
            where t.path != ''
              and not t.disliked and not t.reported
              and coalesce(e.audio_at, 0) = 0
            order by t.liked desc, t.plays desc, t.id desc"""
        ).fetchall()
    return db.execute(
        """select id, artist, title, path
        from tracks
        where path != ''
          and not disliked and not reported
        order by liked desc, plays desc, id desc"""
    ).fetchall()


def export_pending_manifest(
    db: sqlite3.Connection, root: Path, storage: GDriveStorage | None = None
) -> dict:
    """Write pending_audio.json for tracks with audio lacking GPU/DSP embeddings."""
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    rows = _pending_audio_rows(db)
    items = []
    for row in rows:
        path = str(row[3] or "")
        items.append(
            {
                "tid": int(row[0]),
                "artist": str(row[1] or ""),
                "title": str(row[2] or ""),
                "path": path,
                "gdrive_ref": path if path.startswith("gdrive/") else "",
            }
        )
    manifest_path = root / "pending_audio.json"
    fd, tmp_name = tempfile.mkstemp(dir=root, prefix=".pending-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(items, fh, ensure_ascii=False, indent=2)
        Path(tmp_name).replace(manifest_path)
    finally:
        Path(tmp_name).unlink(missing_ok=True)

    uploaded = bool(
        storage is not None and storage.is_configured() and storage.upload_meta(manifest_path, "pending_audio.json")
    )
    return {"pending": len(items), "uploaded": uploaded, "path": str(manifest_path)}


def sync_features_from_gdrive(
    db: sqlite3.Connection, root: Path, storage: GDriveStorage
) -> dict:
    """Pull _meta/features_delta.jsonl from GDrive and ingest new/changed records."""
    if storage is None or not storage.is_configured():
        return {"imported": 0, "presets": False, "skipped": True}

    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    local_file = root / "features_delta.jsonl"
    if not storage.download_meta("features_delta.jsonl", local_file):
        return {"imported": 0, "presets": False, "skipped": True}

    file_hash = _sha256_file(local_file)
    if _get_setting(db, "gdrive_features_hash") == file_hash:
        return {"imported": 0, "presets": False, "skipped": True}

    from .recsys_v2 import ingest_feature_record

    imported = 0
    presets = False
    with db:
        with local_file.open("r", encoding="utf-8") as fh:
            for line_no, raw in enumerate(fh, 1):
                line = raw.strip()
                if not line:
                    continue
                try:
                    data = json.loads(line)
                except ValueError:
                    log.warning("Skipping invalid JSON on features_delta.jsonl line %d", line_no)
                    continue
                if not isinstance(data, dict):
                    continue
                try:
                    tid, kind = ingest_feature_record(db, data)
                except Exception as exc:
                    log.warning("Failed to ingest feature record line %d: %s", line_no, exc)
                    continue
                if kind == "clap_presets":
                    presets = True
                elif tid is not None:
                    imported += 1
        _put_setting(db, "gdrive_features_hash", file_hash)
        _put_setting(db, "gdrive_last_sync", time.time())

    return {"imported": imported, "presets": presets, "skipped": False}


def _archive_unarchived_cache(
    db: sqlite3.Connection, root: Path, storage: GDriveStorage, *, limit: int = 10
) -> int:
    """Archive local cache/ files to GDrive while keeping local copies warm in cache/."""
    if not storage.is_configured():
        return 0
    rows = db.execute(
        """select id, path from tracks
        where path like 'cache/%' and not disliked and not reported
        order by liked desc, plays desc, id desc
        limit ?""",
        (max(1, int(limit)),),
    ).fetchall()
    archived = 0
    for row in rows:
        tid, rel_path = int(row[0]), str(row[1])
        local_file = Path(root) / rel_path
        if not local_file.is_file():
            continue
        try:
            ref = storage.archive_file(tid, local_file)
            with db:
                db.execute("update tracks set path=? where id=? and path=?", (ref, tid, rel_path))
            archived += 1
        except (subprocess.SubprocessError, OSError, RuntimeError) as exc:
            log.warning("Failed to archive cached track %s to GDrive: %s", tid, exc)
            break
    return archived


def prefetch_batch(
    db: sqlite3.Connection,
    root: Path,
    jobs_factory,
    storage: GDriveStorage | None = None,
    *,
    limit: int = 20,
) -> dict:
    """Download top un-downloaded tracks respecting daily & pool caps, archiving to GDrive."""
    root = Path(root)
    daily_limit = _daily_limit()
    target_pool = _target_pool()
    daily_used = _get_daily_used(db)

    downloaded_pool = int(
        db.execute(
            "select count(*) from tracks where path != '' and not disliked and not reported"
        ).fetchone()[0]
        or 0
    )
    remaining_pool = max(0, target_pool - downloaded_pool)
    remaining_daily = max(0, daily_limit - daily_used)
    budget = min(max(0, int(limit)), remaining_daily, remaining_pool)

    stats = {
        "attempted": 0,
        "downloaded": 0,
        "archived": 0,
        "daily_used": daily_used,
        "daily_limit": daily_limit,
        "remaining_pool": remaining_pool,
    }
    if budget <= 0:
        return stats

    blocked_artists = (
        {norm(row[0]) for row in db.execute("select artist from artists where rule='block'")}
        if _has_table(db, "artists")
        else set()
    )
    failed_recent: set[int] = set()
    if _has_table(db, "source_jobs"):
        now = time.time()
        failed_recent = {
            int(r[0])
            for r in db.execute(
                """select tid from source_jobs
                where (state='missing' and updated>?) or (state='error' and updated>?)""",
                (now - 86400, now - 3600),
            )
        }

    # Fetch a slightly wider window so artist blocks / recent failures still fill the budget.
    fetch_limit = max(budget * 3, budget + 20)
    rows = db.execute(
        """select t.id, t.artist,
            (select count(*) from links l where l.candidate = t.id or l.seed = t.id)
            + (select count(*) from items it where it.tid = t.id) * 2 as conn
        from tracks t
        where t.path = ''
          and not t.disliked
          and not t.reported
        order by t.liked desc, conn desc, t.plays desc, t.id desc
        limit ?""",
        (fetch_limit,),
    ).fetchall()

    candidates = [
        int(r[0])
        for r in rows
        if int(r[0]) not in failed_recent and norm(str(r[1] or "")) not in blocked_artists
    ][:budget]

    storage_ready = bool(storage is not None and storage.is_configured())
    for tid in candidates:
        jobs = jobs_factory()
        if hasattr(jobs, "can_download") and not jobs.can_download():
            break
        stats["attempted"] += 1
        try:
            ok = bool(jobs.ensure(tid))
        except Throttled as exc:
            log.warning("Prefetch throttled on track %s (%ss); stopping batch", tid, exc.seconds)
            break
        except (ProviderError, OSError, RuntimeError) as exc:
            log.warning("Prefetch failed for track %s: %s", tid, exc)
            continue

        if not ok:
            continue

        stats["downloaded"] += 1
        daily_used += 1
        _set_daily_used(db, daily_used)

        if storage_ready and storage is not None:
            row = db.execute("select path from tracks where id=?", (tid,)).fetchone()
            rel_path = str(row[0] or "") if row else ""
            if rel_path.startswith(("cache/", "files/")):
                local_file = root / rel_path
                if local_file.is_file():
                    try:
                        ref = storage.archive_file(tid, local_file)
                        if rel_path.startswith("cache/"):
                            with db:
                                db.execute(
                                    "update tracks set path=? where id=? and path=?",
                                    (ref, tid, rel_path),
                                )
                        stats["archived"] += 1
                    except (subprocess.SubprocessError, OSError, RuntimeError) as exc:
                        log.warning("Failed to archive prefetched track %s: %s", tid, exc)

    downloaded_pool_now = int(
        db.execute(
            "select count(*) from tracks where path != '' and not disliked and not reported"
        ).fetchone()[0]
        or 0
    )
    stats["daily_used"] = daily_used
    stats["remaining_pool"] = max(0, target_pool - downloaded_pool_now)
    return stats


def gdrive_status(db: sqlite3.Connection, storage: GDriveStorage | None = None) -> dict:
    """Return GDrive cold archive and nightly pre-fetch status counts."""
    st = storage if storage is not None else GDriveStorage.from_env()
    archived_tracks = int(
        db.execute("select count(*) from tracks where path like 'gdrive/%'").fetchone()[0] or 0
    )
    local_cache_tracks = int(
        db.execute("select count(*) from tracks where path like 'cache/%'").fetchone()[0] or 0
    )
    pending_audio_features = len(_pending_audio_rows(db))
    last_sync = _get_setting(db, "gdrive_last_sync", None)
    return {
        "configured": bool(st.is_configured()),
        "remote": st.remote,
        "rclone_available": bool(st.rclone_available()),
        "archived_tracks": archived_tracks,
        "local_cache_tracks": local_cache_tracks,
        "pending_audio_features": pending_audio_features,
        "daily_prefetched": _get_daily_used(db),
        "daily_limit": _daily_limit(),
        "target_pool": _target_pool(),
        "last_sync": last_sync,
    }


def _wait(stop_event: threading.Event | None, seconds: float) -> None:
    if stop_event is not None:
        stop_event.wait(seconds)
    else:
        time.sleep(seconds)


def process_gdrive(
    app_context,
    get_db,
    root: Path,
    jobs_factory,
    *,
    stop_event: threading.Event | None = None,
    idle_sleep: float = 300.0,
    active_sleep: float = 30.0,
    prefetch_limit: int = 5,
    archive_limit: int = 10,
) -> None:
    """Polite background daemon for GDrive archiving, feature sync, and candidate pre-fetch."""
    root = Path(root)
    while stop_event is None or not stop_event.is_set():
        worked = False
        try:
            with app_context():
                con = get_db()
                if not _has_table(con, "enrich_state"):
                    ensure_schema(con)
                storage = GDriveStorage.from_env()
                perms = _get_setting(con, "permissions", {}) or {}
                prefetch_enabled = isinstance(perms, dict) and bool(perms.get("prefetch_pool"))

                if storage.is_configured():
                    archived = _archive_unarchived_cache(con, root, storage, limit=archive_limit)
                    sync_res = sync_features_from_gdrive(con, root, storage)
                    export_pending_manifest(con, root, storage)
                    if archived > 0 or sync_res.get("imported", 0) > 0 or sync_res.get("presets"):
                        worked = True

                if prefetch_enabled:
                    pf_res = prefetch_batch(
                        con,
                        root,
                        jobs_factory,
                        storage if storage.is_configured() else None,
                        limit=prefetch_limit,
                    )
                    if pf_res.get("downloaded", 0) > 0 or pf_res.get("archived", 0) > 0:
                        worked = True
        except Exception:
            log.exception("Could not run GDrive/prefetch cycle")
            _wait(stop_event, max(30.0, active_sleep))
            continue
        _wait(stop_event, active_sleep if worked else idle_sleep)
