"""Local LRU cache for cloud copies and downloaded tracks; liked tracks stay permanent."""

import hashlib
import logging
import shutil
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path
from sqlite3 import Connection
from typing import Any

from library import EXT, audio_info, upsert

from .covers import extract_embedded_cover
from .network import ProviderError

log = logging.getLogger(__name__)
cache_lock = threading.Lock()


@dataclass
class LibraryCache:
    db: Connection
    root: Path
    cloud: str | None
    limit: int
    gdrive: Any = None

    def resolve(self, t, protect=()):
        path = t["path"]
        if path.startswith("cache/"):
            cached = self.root / path
            with cache_lock:
                if cached.is_file():
                    cached.touch()
                    return cached
            raise FileNotFoundError()
        if path.startswith("gdrive/"):
            return self._resolve_gdrive(t, path, protect)
        if not path.startswith("cloud/"):
            return self.root / path
        if not self.cloud:
            raise FileNotFoundError()
        src = (Path(self.cloud) / path[6:]).resolve()
        if not src.is_relative_to(Path(self.cloud).resolve()):
            raise PermissionError()
        cache = self.root / "cache"
        dst = cache / (str(t["id"]) + src.suffix.lower())
        with cache_lock:
            if dst.is_file():
                dst.touch()
                return dst
        if not src.is_file():
            raise FileNotFoundError()
        size = src.stat().st_size
        if size > self.limit or shutil.disk_usage(self.root).free < size + 100 * 1024**2:
            return src
        # A slow mount must not hold the cache lock while the listener skips a track.
        with tempfile.NamedTemporaryFile(dir=self.root, delete=False) as tmp:
            try:
                with cache_lock:
                    if self.eviction_plan(cache, size, protect) is None:
                        return src
                with src.open("rb") as inp:
                    shutil.copyfileobj(inp, tmp)
                tmp.flush()
                with cache_lock:
                    if dst.is_file():
                        return dst
                    if (
                        self.db.execute("select path from tracks where id=?", (t["id"],)).fetchone()[0]
                        != path
                    ):
                        return src
                    evict = self.eviction_plan(cache, tmp.tell(), protect)
                    if evict is None:
                        return src
                    self._evict(evict)
                    Path(tmp.name).replace(dst)
            finally:
                Path(tmp.name).unlink(missing_ok=True)
        return dst

    def store_cached(self, tid: int, staged, protect=()) -> str:
        """Publish into files/ if liked, otherwise into the LRU cache/ directory."""
        row = self.db.execute("select liked from tracks where id=?", (tid,)).fetchone()
        if row and row[0]:
            staged.publish(self.root)
            return staged.relative
        cache = self.root / "cache"
        cache.mkdir(parents=True, exist_ok=True)
        suffix = Path(staged.relative).suffix.lower()
        size = staged.temp.stat().st_size
        if size > self.limit or shutil.disk_usage(self.root).free < size + 100 * 1024**2:
            raise ProviderError("Недостаточно места в кеше")
        dst = cache / f"{tid}{suffix}"
        with cache_lock:
            evict = self.eviction_plan(cache, size, protect)
            if evict is None:
                raise ProviderError("Недостаточно места в кеше")
            self._evict(evict)
            staged.publish_to(dst)
        return f"cache/{dst.name}"

    def promote_liked(self, tid: int) -> None:
        """Move a liked cached track into permanent files/ storage."""
        row = self.db.execute("select path from tracks where id=?", (tid,)).fetchone()
        if not row or not row[0].startswith("cache/"):
            return
        with cache_lock:
            src = self.root / row[0]
            if not src.is_file():
                return
            digest = hashlib.sha256()
            with src.open("rb") as fh:
                for block in iter(lambda: fh.read(64 * 1024), b""):
                    digest.update(block)
            relative = "files/" + digest.hexdigest() + src.suffix.lower()
            target = self.root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                src.unlink(missing_ok=True)
            else:
                src.replace(target)
            self.db.execute("update tracks set path=? where id=?", (relative, tid))

    def _resolve_gdrive(self, t, path: str, protect=()) -> Path:
        suffix = Path(path[7:]).suffix.lower()
        cache = self.root / "cache"
        cache.mkdir(parents=True, exist_ok=True)
        dst = cache / (str(t["id"]) + suffix)
        with cache_lock:
            if dst.is_file():
                dst.touch()
                return dst
        if self.gdrive is None or not self.gdrive.is_configured():
            raise FileNotFoundError()
        with tempfile.NamedTemporaryFile(dir=self.root, prefix=".gdrive-dl-", suffix=suffix, delete=False) as tmp:
            tmp_path = Path(tmp.name)
        try:
            try:
                self.gdrive.fetch_to_cache(path, tmp_path)
            except Exception as exc:
                log.warning("Failed to fetch %s from GDrive: %s", path, exc)
                raise FileNotFoundError() from exc
            size = tmp_path.stat().st_size
            if size > self.limit or shutil.disk_usage(self.root).free < size + 100 * 1024**2:
                raise FileNotFoundError()
            with cache_lock:
                if dst.is_file():
                    dst.touch()
                    return dst
                row = self.db.execute("select path from tracks where id=?", (t["id"],)).fetchone()
                if not row or row[0] != path:
                    raise FileNotFoundError()
                evict = self.eviction_plan(cache, size, protect)
                if evict is None:
                    raise FileNotFoundError()
                self._evict(evict)
                tmp_path.replace(dst)
        finally:
            tmp_path.unlink(missing_ok=True)
        return dst

    def _evict(self, files: list[Path]) -> None:
        if not files:
            return
        gdrive_ready = bool(self.gdrive is not None and self.gdrive.is_configured())
        updates: list[tuple[str, str]] = []
        for f in files:
            name = f"cache/{f.name}"
            new_path = ""
            if gdrive_ready and f.is_file():
                row = self.db.execute("select id from tracks where path=?", (name,)).fetchone()
                if row:
                    try:
                        new_path = self.gdrive.archive_file(int(row[0]), f)
                    except Exception as exc:
                        log.warning("GDrive archive during cache eviction failed for %s: %s", name, exc)
                        new_path = ""
            f.unlink(missing_ok=True)
            updates.append((new_path, name))
        # Only update cache/ tracks; cloud/ and already-archived gdrive/ tracks keep their path.
        if self.db.in_transaction:
            for new_path, name in updates:
                self.db.execute("update tracks set path=? where path=?", (new_path, name))
        else:
            with self.db:
                for new_path, name in updates:
                    self.db.execute("update tracks set path=? where path=?", (new_path, name))

    def eviction_plan(self, cache, size, protect):
        files = sorted(cache.glob("*"), key=lambda p: p.stat().st_mtime)
        excess = sum(p.stat().st_size for p in files) + size - self.limit
        if excess <= 0:
            return []
        pins = {str(x[0]) for x in self.db.execute("select id from tracks where liked")}
        pins.update(map(str, protect))
        evict = []
        for f in files:
            if f.stem not in pins:
                evict.append(f)
                excess -= f.stat().st_size
                if excess <= 0:
                    return evict
        return None

    def scan(self):
        if not self.cloud or not Path(self.cloud).is_dir():
            raise ValueError("Настрой WAVE_LIBRARY на сервере")
        n = 0
        base = Path(self.cloud).resolve()
        for p in base.rglob("*"):
            if p.suffix.lower() not in EXT or not p.resolve().is_relative_to(base):
                continue
            try:
                info = audio_info(str(p), p.name)
                with self.db:
                    i = upsert(self.db, info, "cloud", "cloud/" + str(p.relative_to(base)))
                    with cache_lock:
                        (self.root / "cache" / (str(i) + p.suffix.lower())).unlink(missing_ok=True)
                extract_embedded_cover(self.root, i, p)
                n += 1
            except (ValueError, OSError):
                continue
        return n
