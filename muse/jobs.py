"""Single-consumer queue and single-flight on-demand/streaming resolver for track audio."""

import json
import logging
import sqlite3
import threading
import time
from contextlib import closing, nullcontext
from pathlib import Path

from engine import norm
from library import upsert

from .audio import download, download_ytdlp
from .cache import LibraryCache
from .covers import cover_path, extract_embedded_cover, save_cover_url
from .matching import (
    Download,
    Hit,
    Recording,
    Stream,
    Video,
    YtDlpAsset,
    choose,
    rank_candidates,
)
from .network import ProviderError, Throttled
from .providers import CACHE_PROVIDERS, DOWNLOAD_PROVIDERS, Catalogue
from .stream import ActiveStream, resolve_stream_info, streams

log = logging.getLogger(__name__)

_inflight_lock = threading.Lock()
_inflight: dict[int, threading.Event] = {}

SCHEMA = """
create table if not exists source_jobs(
    id integer primary key autoincrement, tid integer unique references tracks on delete cascade,
    sources text not null, automatic integer not null, query text, ref text,
    state text not null default 'pending', provider text, reason text, updated real not null,
    retry_at real default 0, retries integer default 0
);
create index if not exists source_pending on source_jobs(state,automatic,id);
create index if not exists source_updated on source_jobs(updated);
"""


def _acquire_flight(tid: int) -> tuple[bool, threading.Event]:
    with _inflight_lock:
        event = _inflight.get(tid)
        if event is not None:
            return False, event
        event = threading.Event()
        _inflight[tid] = event
        return True, event


def _release_flight(tid: int, event: threading.Event) -> None:
    with _inflight_lock:
        if _inflight.get(tid) is event:
            _inflight.pop(tid, None)
        event.set()


def _save_cover_bg(root: Path, tid: int, url: str, *, overwrite: bool = False) -> None:
    if not url or (not overwrite and cover_path(root, tid)):
        return
    threading.Thread(target=save_cover_url, args=(root, tid, url), daemon=True).start()


def _open_db(root: Path) -> sqlite3.Connection:
    con = sqlite3.connect(root / "wave.db", timeout=15)
    con.row_factory = sqlite3.Row
    con.execute("pragma foreign_keys=on")
    return con


class Jobs:
    def __init__(self, db: sqlite3.Connection, root: Path, catalogue: Catalogue, cache=None):
        self.db, self.root, self.catalogue, self.cache = db, root, catalogue, cache
        self.providers = catalogue.providers

    def permissions(self):
        row = self.db.execute("select value from settings where k='permissions'").fetchone()
        return json.loads(row[0]) if row else {}

    def enabled(self):
        permissions = self.permissions()
        return [key for key in self.providers if permissions.get(key)]

    def can_download(self) -> bool:
        return any(key in DOWNLOAD_PROVIDERS for key in self.enabled())

    def missing(self):
        blocked = {row[0] for row in self.db.execute("select artist from artists where rule='block'")}
        rows = self.db.execute(
            """select id,artist from tracks where path='' and not disliked and not reported
               and origin!='features' order by liked desc,id desc"""
        )
        return [r["id"] for r in rows if norm(r["artist"]) not in blocked]

    def missing_in_list(self, pid: int) -> list[int]:
        blocked = {row[0] for row in self.db.execute("select artist from artists where rule='block'")}
        rows = self.db.execute(
            """select t.id,t.artist from tracks t
               join items i on i.tid=t.id
               where i.pid=? and t.path='' and not t.disliked and not t.reported
               order by t.liked desc,t.id desc""",
            (pid,),
        )
        return [r["id"] for r in rows if norm(r["artist"]) not in blocked]

    def like_selection(self, source: str, query: str, ref: str, song: dict, *, unlike: bool = False) -> tuple[int, int]:
        with self.db:
            self.db.execute("begin immediate")
            payload = {"artist": song["artist"], "title": song["title"]}
            if song.get("album"):
                payload["album"] = song["album"]
            if song.get("duration"):
                payload["duration"] = song["duration"]
            tid = upsert(self.db, payload, "search")
            if not tid:
                raise ValueError("Нет исполнителя или названия")
            if unlike:
                self.db.execute("update tracks set liked=0 where id=?", (tid,))
                self.db.execute(
                    "insert into events(tid,action,at,reward,details) values(?,?,?,?,?)",
                    (tid, "unlike", time.time(), None, "{}"),
                )
                return tid, 0
            self.db.execute("update tracks set liked=1,disliked=0,skipped=0 where id=?", (tid,))
            try:
                self.db.execute("update tracks set candidate=0 where id=?", (tid,))
            except sqlite3.OperationalError:
                pass
            self.db.execute(
                "insert into events(tid,action,at,reward,details) values(?,?,?,?,?)",
                (tid, "like", time.time(), 1.0, "{}"),
            )
            if self.cache is not None:
                self.cache.promote_liked(tid)
            dl_source = source if source in DOWNLOAD_PROVIDERS else ""
            count = self.enqueue(
                [tid],
                source=dl_source,
                query=query if dl_source else "",
                ref=ref if dl_source else "",
            )
        if song.get("cover_url"):
            _save_cover_bg(self.root, tid, song["cover_url"])
        return tid, count

    def upsert_hit(self, source: str, song: dict) -> int:
        payload = {"artist": song["artist"], "title": song["title"]}
        if song.get("album"):
            payload["album"] = song["album"]
        if song.get("duration"):
            payload["duration"] = song["duration"]
        with self.db:
            tid = upsert(self.db, payload, "search")
        if not tid:
            raise ValueError("Нет исполнителя или названия")
        if song.get("cover_url"):
            _save_cover_bg(self.root, tid, song["cover_url"])
        return tid

    def add_selection(self, source, query, ref, song):
        with self.db:
            payload = {"artist": song["artist"], "title": song["title"]}
            if song.get("album"):
                payload["album"] = song["album"]
            if song.get("duration"):
                payload["duration"] = song["duration"]
            tid = upsert(self.db, payload, "search")
            if not tid:
                raise ValueError("Нет исполнителя или названия")
            count = self.enqueue([tid], source=source, query=query, ref=ref)
        if song.get("cover_url"):
            _save_cover_bg(self.root, tid, song["cover_url"])
        return tid, count

    def replace_version(
        self,
        tid: int,
        source: str,
        query: str,
        ref: str,
        song: dict,
        *,
        fallback_hit=None,
    ) -> tuple[int, bool, bool]:
        """Replace audio on an existing track immediately without changing artist, title, likes, playlists, or history."""
        if source not in self.enabled():
            raise ValueError("Разреши этот источник в настройках")
        active = streams.get(tid)
        if active is not None:
            streams.unregister(tid, active)
        old_path = ""
        should_delete = False
        with self.db:
            self.db.execute("begin immediate")
            row = self.db.execute("select id, path, stream, meta from tracks where id=?", (tid,)).fetchone()
            if not row:
                raise ValueError("Трек не найден")
            old_path = row["path"] or ""
            meta = json.loads(row["meta"] or "{}")
            for key in ("youtube", "share", "openverse"):
                meta.pop(key, None)
            meta["v"] = int(time.time() * 1000)
            self.db.execute(
                "update tracks set path='', stream='', meta=? where id=?",
                (json.dumps(meta), tid),
            )
            if old_path.startswith(("files/", "cache/")):
                other = self.db.execute(
                    "select 1 from tracks where path=? and id!=? limit 1", (old_path, tid)
                ).fetchone()
                should_delete = other is None
        if should_delete:
            target = (self.root / old_path).resolve()
            if target.is_relative_to(self.root.resolve()):
                target.unlink(missing_ok=True)
        elif old_path.startswith("cloud/"):
            cache_dir = self.root / "cache"
            if cache_dir.is_dir():
                for cached_file in cache_dir.glob(f"{tid}.*"):
                    cached_file.unlink(missing_ok=True)
        if song.get("cover_url"):
            _save_cover_bg(self.root, tid, song["cover_url"], overwrite=True)

        hit = None
        try:
            hits = self.catalogue.search(source, query)
            hit = next((h for h in hits if h.ref == ref), None)
        except (OSError, ValueError) as exc:
            log.warning("Immediate replace lookup %s failed for %s: %s", source, tid, exc)
            if isinstance(exc, Throttled):
                self.catalogue.pause(source, exc.seconds)
        if hit is None and fallback_hit is not None:
            hit = fallback_hit

        if hit is not None and isinstance(hit.asset, Video) and any(
            k in self.enabled() for k in ("ytmusic", "ytsearch", "youtube")
        ):
            rec = hit.song
            hit = Hit(
                rec,
                hit.ref,
                YtDlpAsset(f"https://music.youtube.com/watch?v={hit.asset.video_id}", rec.cover_url),
            )

        dl_source = "ytmusic" if source == "youtube" and hit is not None and isinstance(hit.asset, YtDlpAsset) else source
        if hit is not None and (dl_source in DOWNLOAD_PROVIDERS or isinstance(hit.asset, YtDlpAsset)):
            ready, is_streaming = self.ensure_stream(
                tid, preferred=(dl_source, hit), wait_complete=False
            )
            return tid, ready, is_streaming

        if hit is not None and isinstance(hit.asset, Stream):
            with self.db:
                fresh = self.db.execute("select meta from tracks where id=?", (tid,)).fetchone()
                if fresh:
                    m = json.loads(fresh["meta"] or "{}")
                    m["share"] = hit.asset.share
                    if hit.song.duration:
                        m["duration"] = hit.song.duration
                    self.db.execute(
                        "update tracks set stream=?, origin=?, meta=? where id=?",
                        (hit.asset.url, source, json.dumps(m), tid),
                    )
            return tid, True, False

        with self.db:
            self.enqueue([tid], source=source, query=query, ref=ref)
        return tid, False, False

    def recent(self):
        return self.db.execute(
            """select t.*,j.state,j.provider,j.reason from source_jobs j join tracks t on t.id=j.tid
               where j.state!='pending' order by j.updated desc limit 10"""
        )

    def enqueue(self, ids, *, automatic=False, source="", query="", ref=""):
        # Called in the same transaction as import. No network work on the request thread.
        permissions = self.permissions()
        if automatic and not permissions.get("automatic"):
            return 0
        names = [key for key in self.enabled() if not source or source == key]
        if not names:
            if automatic:
                return 0
            raise ValueError("Разреши хотя бы один источник в настройках")
        count = 0
        for tid in dict.fromkeys(ids):
            row = self.db.execute(
                """select t.path,t.stream,json_extract(t.meta,'$.youtube') as youtube,j.state from tracks t left join source_jobs j on j.tid=t.id
                   where t.id=?""",
                (tid,),
            ).fetchone()
            if not row or row["path"] or (row["stream"] and permissions.get("jamendo")):
                continue
            if row["state"] == "pending" and not ref:
                continue
            if automatic and row["state"] in ("missing", "error"):
                continue
            eligible = [k for k in names if k != "youtube" or ref or not row["youtube"]]
            if not eligible:
                continue
            self.db.execute(
                """insert or replace into source_jobs(tid,sources,automatic,query,ref,updated)
                   values(?,?,?,?,?,?)""",
                (tid, json.dumps(eligible), automatic, query, ref, time.time()),
            )
            count += 1
        return count

    def active(self, job, name):
        perms = self.permissions()
        if not perms.get(name) or (job["automatic"] and not perms.get("automatic")):
            return False
        row = self.db.execute(
            """select t.path,t.stream,t.meta from tracks t join source_jobs j on t.id=j.tid
               where j.id=? and j.state='pending'""",
            (job["id"],),
        ).fetchone()
        return bool(
            row
            and not row["path"]
            and not (row["stream"] and perms.get("jamendo"))
            and row["meta"] == job["meta"]
        )

    def finish(self, job, state, name="", reason=""):
        self.db.execute(
            "update source_jobs set state=?,provider=?,reason=?,updated=? where id=? and state='pending'",
            (state, name, reason, time.time(), job["id"]),
        )

    def _is_ready(self, row, perms: dict) -> bool:
        path = row["path"] or ""
        if path.startswith("cache/"):
            return (self.root / path).is_file()
        if path:
            return True
        return bool(row["stream"] and perms.get("jamendo"))

    def _save_cover(self, tid: int, audio_path: Path, cover_url: str) -> None:
        if cover_path(self.root, tid):
            return
        if cover_url and save_cover_url(self.root, tid, cover_url):
            return
        if audio_path.is_file():
            extract_embedded_cover(self.root, tid, audio_path)

    def _publish_file(self, tid: int, name: str, file, protect=()) -> str:
        if name in CACHE_PROVIDERS and self.cache is not None:
            return self.cache.store_cached(tid, file, protect=protect)
        file.publish(self.root)
        return file.relative

    def _download_context(self, asset, duration: int):
        if isinstance(asset, YtDlpAsset):
            return download_ytdlp(self.root, asset, duration)
        if isinstance(asset, Download):
            return download(self.root, asset, duration)
        return nullcontext()

    def _start_progressive(self, tid: int, name: str, hit, protect=(), cache_limit: int = 0) -> ActiveStream:
        info = resolve_stream_info(hit.asset)
        if info["cover_url"] or hit.song.cover_url:
            _save_cover_bg(self.root, tid, info["cover_url"] or hit.song.cover_url)
        if info["duration"] or hit.song.album:
            with self.db:
                row = self.db.execute("select meta from tracks where id=?", (tid,)).fetchone()
                if row:
                    meta = json.loads(row["meta"])
                    if info["duration"] and not meta.get("duration"):
                        meta["duration"] = info["duration"]
                    if hit.song.album and not meta.get("album"):
                        meta["album"] = hit.song.album
                    self.db.execute("update tracks set meta=? where id=?", (json.dumps(meta), tid))

        root = self.root
        limit = cache_limit or (self.cache.limit if self.cache is not None else 5120 * 1024**2)
        protected = tuple(protect)

        def on_complete(active: ActiveStream, staged) -> None:
            with closing(_open_db(root)) as con:
                with con:
                    con.execute("begin immediate")
                    fresh = con.execute("select path,meta from tracks where id=?", (tid,)).fetchone()
                    if not fresh:
                        return
                    if fresh["path"] and not fresh["path"].startswith("cache/"):
                        return
                    if name in CACHE_PROVIDERS:
                        stored = LibraryCache(con, root, None, limit).store_cached(
                            tid, staged, protect=protected
                        )
                    else:
                        staged.publish(root)
                        stored = staged.relative
                    meta = json.loads(fresh["meta"])
                    if staged.info.get("duration"):
                        meta["duration"] = staged.info["duration"]
                    if staged.info.get("album") and not meta.get("album"):
                        meta["album"] = staged.info["album"]
                    con.execute(
                        "update tracks set path=?,origin=?,meta=? where id=?",
                        (stored, name, json.dumps(meta), tid),
                    )
                    con.execute(
                        """insert or replace into source_jobs(tid,sources,automatic,query,ref,state,provider,reason,updated)
                           values(?,?,?,?,?,?,?,?,?)""",
                        (tid, json.dumps([name]), 1, "", "", "file", name, "", time.time()),
                    )
            if not cover_path(root, tid):
                extract_embedded_cover(root, tid, root / stored)

        def on_finish(active: ActiveStream) -> None:
            streams.unregister(tid, active)

        active = ActiveStream(tid, root, info, name, on_complete, on_finish)
        streams.register(tid, active)
        return active.start()

    def ensure_stream(
        self,
        tid: int,
        *,
        protect=(),
        cache=None,
        preferred=None,
        wait_complete: bool = False,
    ) -> tuple[bool, bool]:
        """Resolve a track for immediate streaming or full download. Returns (ready, is_streaming)."""
        existing = streams.get(tid)
        if existing is not None:
            if wait_complete:
                ok = existing.wait_done(timeout=90.0)
                return ok, False
            ok = existing.wait_ready(timeout=15.0)
            return ok, not existing.done and ok

        owner, event = _acquire_flight(tid)
        if not owner:
            event.wait(timeout=90)
            active = streams.get(tid)
            if active is not None:
                if wait_complete:
                    return active.wait_done(timeout=90.0), False
                ok = active.wait_ready(timeout=15.0)
                return ok, not active.done and ok
            row = self.db.execute("select path,stream from tracks where id=?", (tid,)).fetchone()
            return bool(row and self._is_ready(row, self.permissions())), False
        try:
            return self._ensure_owner(
                tid,
                protect=protect,
                cache=cache or self.cache,
                preferred=preferred,
                wait_complete=wait_complete,
            )
        finally:
            _release_flight(tid, event)

    def ensure(self, tid: int, *, protect=(), cache=None) -> bool:
        """Resolve and fully download a single track into local storage/cache."""
        ready, _ = self.ensure_stream(tid, protect=protect, cache=cache, wait_complete=True)
        return ready

    def _try_full_download(self, tid: int, name: str, hit, duration: int, protect, active_cache, wait_complete: bool) -> bool:
        with self._download_context(hit.asset, duration) as file:
            if file is None:
                return False
            with self.db:
                self.db.execute("begin immediate")
                fresh = self.db.execute(
                    "select path,stream,meta from tracks where id=?", (tid,)
                ).fetchone()
                if not fresh or self._is_ready(fresh, self.permissions()):
                    return True
                if name in CACHE_PROVIDERS and active_cache is not None:
                    stored = active_cache.store_cached(tid, file, protect=protect)
                else:
                    file.publish(self.root)
                    stored = file.relative
                updated_meta = json.loads(fresh["meta"])
                updated_meta["duration"] = file.info["duration"]
                if hit.song.album and not updated_meta.get("album"):
                    updated_meta["album"] = hit.song.album
                if name == "openverse":
                    updated_meta["openverse"] = hit.ref
                self.db.execute(
                    "update tracks set path=?,origin=?,meta=? where id=?",
                    (stored, name, json.dumps(updated_meta), tid),
                )
                self.db.execute(
                    """insert or replace into source_jobs(tid,sources,automatic,query,ref,state,provider,reason,updated)
                       values(?,?,?,?,?,?,?,?,?)""",
                    (tid, json.dumps([name]), 1, "", "", "file", name, "", time.time()),
                )
            cover_url = getattr(file, "cover_url", "") or hit.song.cover_url
            if wait_complete:
                self._save_cover(tid, self.root / stored, cover_url)
            else:
                _save_cover_bg(self.root, tid, cover_url)
            return True

    def _try_candidate(
        self,
        tid: int,
        name: str,
        hit,
        song: Recording,
        protect,
        active_cache,
        wait_complete: bool,
        *,
        explicit_hit: bool = False,
    ) -> tuple[bool, bool] | None:
        if isinstance(hit.asset, YtDlpAsset) and not wait_complete:
            active = self._start_progressive(
                tid, name, hit, protect=protect, cache_limit=active_cache.limit if active_cache else 0
            )
            if active.wait_ready(timeout=15.0):
                return True, not active.done
            raise ProviderError(active.failed or "Источник не отдал поток аудио")
        expected_duration = (hit.song.duration or 0) if explicit_hit else (song.duration or hit.song.duration)
        if self._try_full_download(
            tid, name, hit, expected_duration, protect, active_cache, wait_complete
        ):
            return True, False
        return None

    def _ensure_owner(
        self,
        tid: int,
        *,
        protect=(),
        cache=None,
        preferred=None,
        wait_complete: bool = False,
    ) -> tuple[bool, bool]:
        perms = self.permissions()
        row = self.db.execute(
            "select id,artist,title,path,stream,meta from tracks where id=?", (tid,)
        ).fetchone()
        if not row:
            return False, False
        if self._is_ready(row, perms):
            return True, False
        if row["path"].startswith("cache/"):
            with self.db:
                self.db.execute("update tracks set path='' where id=?", (tid,))

        meta = json.loads(row["meta"])
        song = Recording(row["artist"], row["title"], meta.get("duration", 0), meta.get("album", ""))
        failed, reason = "", ""
        active_cache = cache or self.cache

        if preferred is not None:
            pref_name, pref_hit = preferred
            if pref_name in DOWNLOAD_PROVIDERS and self.permissions().get(pref_name):
                try:
                    result = self._try_candidate(
                        tid,
                        pref_name,
                        pref_hit,
                        song,
                        protect,
                        active_cache,
                        wait_complete,
                        explicit_hit=True,
                    )
                    if result is not None:
                        return result
                except (OSError, ValueError) as exc:
                    reason = str(exc) if isinstance(exc, ProviderError) else "Ошибка источника"
                    log.warning("Preferred source %s failed for %s: %s", pref_name, tid, reason)
                    if isinstance(exc, Throttled):
                        self.catalogue.pause(pref_name, exc.seconds)
                    failed = pref_name

        sources = [key for key in self.enabled() if key in DOWNLOAD_PROVIDERS]
        if not sources:
            return False, False

        for name in sources:
            if not self.permissions().get(name):
                continue
            provider = self.providers[name]
            try:
                hits = self.catalogue.search(name, provider.query(song))
                candidates = rank_candidates(song, hits, limit=4)
            except (OSError, ValueError) as exc:
                reason = str(exc) if isinstance(exc, ProviderError) else "Ошибка поиска"
                log.warning("On-demand search %s failed for %s: %s (%s)", name, tid, reason, type(exc).__name__)
                if isinstance(exc, Throttled):
                    self.catalogue.pause(name, exc.seconds)
                failed = name
                continue

            for hit in candidates:
                try:
                    result = self._try_candidate(
                        tid, name, hit, song, protect, active_cache, wait_complete
                    )
                    if result is not None:
                        return result
                except (OSError, ValueError) as exc:
                    reason = str(exc) if isinstance(exc, ProviderError) else "Ошибка загрузки аудио"
                    log.warning(
                        "On-demand candidate %s/%s failed for %s: %s (%s)",
                        name,
                        hit.ref,
                        tid,
                        reason,
                        type(exc).__name__,
                    )
                    failed = name
                    if isinstance(exc, Throttled):
                        self.catalogue.pause(name, exc.seconds)
                        break

        with self.db:
            self.db.execute(
                """insert or replace into source_jobs(tid,sources,automatic,query,ref,state,provider,reason,updated)
                   values(?,?,?,?,?,?,?,?,?)""",
                (
                    tid,
                    json.dumps(sources),
                    1,
                    "",
                    "",
                    "error" if failed else "missing",
                    failed,
                    reason,
                    time.time(),
                ),
            )
        return False, False

    def work_one(self):
        job = self.db.execute(
            """select j.*,t.artist,t.title,t.meta from source_jobs j join tracks t on t.id=j.tid
               where j.state='pending' and j.retry_at<=? order by j.automatic,j.id limit 1""",
            (time.time(),),
        ).fetchone()
        if job is None:
            return False
        owner, event = _acquire_flight(job["tid"])
        if not owner:
            return False
        try:
            meta = json.loads(job["meta"])
            song = Recording(job["artist"], job["title"], meta.get("duration", 0), meta.get("album", ""))
            self.resolve(job, song)
        finally:
            _release_flight(job["tid"], event)
        return True

    def resolve(self, job, song):
        status, failed, reason = "skipped", "", ""
        retry = 0
        for name in json.loads(job["sources"]):
            if name not in self.providers or not self.active(job, name):
                continue
            provider = self.providers[name]
            status = "missing"
            try:
                hits = self.catalogue.search(name, job["query"] or provider.query(song))
                if name in CACHE_PROVIDERS and not job["ref"]:
                    candidates = rank_candidates(song, hits, limit=4)
                else:
                    hit = choose(song, hits, job["ref"], pick_best=bool(job["ref"]))
                    candidates = [hit] if hit else []
                for hit in candidates:
                    if not self.active(job, name):
                        break
                    try:
                        if self.attach(job, name, hit, song.duration):
                            return
                    except (OSError, ValueError) as exc:
                        reason = str(exc) if isinstance(exc, ProviderError) else "Ошибка проверки аудио"
                        log.warning("Source %s/%s failed: %s (%s)", name, hit.ref, reason, type(exc).__name__)
                        failed = name
                        if isinstance(exc, Throttled):
                            self.catalogue.pause(name, exc.seconds)
                            retry = max(retry, exc.seconds)
                            break
            except (OSError, ValueError) as exc:
                # Third-party exceptions can contain credential-bearing URLs.
                reason = str(exc) if isinstance(exc, ProviderError) else "Ошибка поиска или проверки аудио"
                log.warning("Source %s failed: %s (%s)", name, reason, type(exc).__name__)
                if isinstance(exc, Throttled):
                    self.catalogue.pause(name, exc.seconds)
                    retry = max(retry, exc.seconds)
                failed = name
        with self.db:
            if retry and job["retries"] < 2 and retry <= 300:
                self.db.execute(
                    """update source_jobs set retry_at=?,retries=retries+1
                       where id=? and state='pending'""",
                    (time.time() + retry + 1, job["id"]),
                )
            else:
                self.finish(job, "error" if failed else status, failed, reason)

    def attach(self, job, name, hit, duration):
        asset = hit.asset
        expected_duration = (hit.song.duration or 0) if job["ref"] else (duration or hit.song.duration)
        staged = self._download_context(asset, expected_duration)
        stored_path = ""
        cover_url = hit.song.cover_url
        with staged as file, self.db:
            # Only lock while publishing. Re-check changes made during search and download.
            self.db.execute("begin immediate")
            if not self.active(job, name):
                return False
            meta = json.loads(job["meta"])
            if isinstance(asset, Video):
                meta["youtube"] = asset.video_id
                state = "video"
            elif isinstance(asset, Stream):
                meta["share"] = asset.share
                self.db.execute("update tracks set stream=? where id=?", (asset.url, job["tid"]))
                state = "stream"
            else:
                stored_path = self._publish_file(job["tid"], name, file)
                self.db.execute(
                    "update tracks set path=?,origin=? where id=?", (stored_path, name, job["tid"])
                )
                meta["duration"] = file.info["duration"]
                if hit.song.album and not meta.get("album"):
                    meta["album"] = hit.song.album
                if name == "openverse":
                    meta["openverse"] = hit.ref
                cover_url = getattr(file, "cover_url", "") or cover_url
                state = "file"
            if hit.song.duration:
                meta.setdefault("duration", hit.song.duration)
            self.db.execute("update tracks set meta=? where id=?", (json.dumps(meta), job["tid"]))
            self.finish(job, state, name)
        if stored_path or cover_url:
            audio_path = (self.root / stored_path) if stored_path else Path()
            self._save_cover(job["tid"], audio_path, cover_url)
        return True

    def summary(self):
        return dict(self.db.execute("select state,count(*) from source_jobs group by state"))

    def cancel(self):
        self.db.execute(
            "update source_jobs set state='skipped',updated=? where state='pending'", (time.time(),)
        )


def process_jobs(context, jobs):
    while True:
        try:
            with context():
                worked = jobs().work_one()
            time.sleep(1.2 if worked else 2)
        except Exception:
            log.exception("Could not process source queue")
            time.sleep(5)
