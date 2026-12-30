"""HTTP interface for interactive search, instant online play, and the persistent queue."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict

from flask import Blueprint, abort, current_app, jsonify
from itsdangerous import BadSignature, URLSafeTimedSerializer

from engine import norm

from .network import ProviderError, Throttled
from .providers import DOWNLOAD_PROVIDERS


def selection():
    return URLSafeTimedSerializer(current_app.secret_key, salt="source-choice")


def _search_priority(enabled: list[str]) -> list[str]:
    preferred = [k for k in ("subsonic", "soundcloud", "ytmusic", "jamendo", "ytsearch") if k in enabled]
    return preferred or enabled


def _lookup_in_library(db, songs: list[dict]) -> dict[str, dict]:
    keys = [norm(s["artist"]) + "\n" + norm(s["title"]) for s in songs if s.get("artist") and s.get("title")]
    if not keys:
        return {}
    unique = list(dict.fromkeys(keys))
    placeholders = ",".join("?" * len(unique))
    rows = db.execute(f"select id, key, liked from tracks where key in ({placeholders})", unique).fetchall()
    return {row["key"]: {"id": row["id"], "liked": bool(row["liked"])} for row in rows}


def _merge_global_results(queue, query: str) -> list[tuple[str, object]]:
    targets = _search_priority(queue.enabled())
    if not targets:
        return []

    def run_one(name: str):
        try:
            return name, list(queue.catalogue.search(name, query))[:12]
        except (ProviderError, Throttled):
            return name, []

    per_source: dict[str, list] = {}
    with ThreadPoolExecutor(max_workers=min(4, len(targets))) as pool:
        for name, hits in pool.map(run_one, targets):
            per_source[name] = hits

    merged: dict[tuple[str, str], tuple[str, object]] = {}
    order: list[tuple[str, str]] = []
    for name in targets:
        for hit in per_source.get(name, ()):
            key = (norm(hit.song.artist), norm(hit.song.title))
            if key not in merged:
                merged[key] = (name, hit)
                order.append(key)
            else:
                prev_name, prev_hit = merged[key]
                # Enrich missing cover/album from secondary providers (e.g. YT Music -> SoundCloud).
                if (not prev_hit.song.cover_url and hit.song.cover_url) or (
                    not prev_hit.song.album and hit.song.album
                ):
                    from dataclasses import replace

                    enriched_song = replace(
                        prev_hit.song,
                        cover_url=prev_hit.song.cover_url or hit.song.cover_url,
                        album=prev_hit.song.album or hit.song.album,
                    )
                    merged[key] = (prev_name, replace(prev_hit, song=enriched_song))
                # Upgrade metadata-only hit if a downloadable provider matched.
                elif prev_name not in DOWNLOAD_PROVIDERS and name in DOWNLOAD_PROVIDERS:
                    merged[key] = (name, hit)
    return [merged[k] for k in order[:25]]


def source_routes(jobs, public, body):
    api = Blueprint("sources", __name__, url_prefix="/api/sources")

    @api.post("/search")
    def search():
        queue = jobs()
        data = body()
        source = str(data.get("source") or "all")
        query = str(data.get("query") or "").strip()[:600]
        if not query:
            raise ValueError("Введи название")
        if source == "all":
            if not queue.enabled():
                raise ValueError("Разреши хотя бы один источник в настройках")
            pairs = _merge_global_results(queue, query)
        else:
            if source not in queue.enabled():
                raise ValueError("Введи название и разреши источник в настройках")
            pairs = [(source, hit) for hit in queue.catalogue.search(source, query)[:20]]

        song_dicts = [asdict(hit.song) for _, hit in pairs]
        lib_map = _lookup_in_library(queue.db, song_dicts)
        rows = []
        for (src, hit), song in zip(pairs, song_dicts, strict=False):
            token = selection().dumps([src, query, hit.ref, song])
            key = norm(song["artist"]) + "\n" + norm(song["title"])
            entry = lib_map.get(key)
            rows.append(
                dict(
                    song,
                    source=src,
                    inLibrary=entry["id"] if entry else None,
                    liked=entry["liked"] if entry else False,
                    token=token,
                )
            )
        return jsonify(rows=rows)

    @api.post("/add")
    def add():
        try:
            source, query, ref, song = selection().loads(str(body()["token"]), max_age=1800)
        except BadSignature:
            raise ValueError("Обнови результаты поиска") from None
        tid, count = jobs().add_selection(source, query, ref, song)
        return jsonify(id=tid, queued=count)

    @api.post("/like")
    def like_search_hit():
        data = body()
        try:
            source, query, ref, song = selection().loads(str(data["token"]), max_age=1800)
        except BadSignature:
            raise ValueError("Обнови результаты поиска") from None
        queue = jobs()
        tid, count = queue.like_selection(source, query, ref, song, unlike=bool(data.get("unlike")))
        row = queue.db.execute("select * from tracks where id=?", (tid,)).fetchone()
        return jsonify(id=tid, queued=count, track=public(row))

    @api.post("/play")
    def play_search_hit():
        try:
            source, query, ref, song = selection().loads(str(body()["token"]), max_age=1800)
        except BadSignature:
            raise ValueError("Обнови результаты поиска") from None
        queue = jobs()
        tid = queue.upsert_hit(source, song)
        preferred = None
        if source in DOWNLOAD_PROVIDERS:
            try:
                hits = queue.catalogue.search(source, query)
                hit = next((h for h in hits if h.ref == ref), None)
                if hit is not None:
                    preferred = (source, hit)
            except (ProviderError, Throttled):
                preferred = None
        ready, is_streaming = queue.ensure_stream(tid, preferred=preferred, wait_complete=False)
        row = queue.db.execute("select * from tracks where id=?", (tid,)).fetchone()
        return jsonify(id=tid, ready=ready, streaming=is_streaming, track=public(row))

    @api.post("/replace")
    def replace_version():
        data = body()
        tid = data.get("id")
        if type(tid) is not int or tid <= 0:
            raise ValueError("Укажи трек")
        try:
            source, query, ref, song = selection().loads(str(data["token"]), max_age=1800)
        except BadSignature:
            raise ValueError("Обнови результаты поиска") from None
        queue = jobs()
        if not queue.db.execute("select 1 from tracks where id=?", (tid,)).fetchone():
            abort(404)
        tid, count = queue.replace_version(tid, source, query, ref, song)
        row = queue.db.execute("select * from tracks where id=?", (tid,)).fetchone()
        return jsonify(id=tid, queued=count, track=public(row))

    @api.post("/jobs")
    def enqueue():
        queue = jobs()
        data = body()
        with queue.db:
            if data.get("cancel"):
                queue.cancel()
                return jsonify(queued=0)
            if data.get("missing") is True:
                return jsonify(queued=queue.enqueue(queue.missing()))
            if data.get("list") is not None:
                pid = data["list"]
                if type(pid) is not int or pid <= 0:
                    raise ValueError("Invalid playlist id")
                return jsonify(queued=queue.enqueue(queue.missing_in_list(pid)))
            ids = data["ids"]
            if not isinstance(ids, list) or len(ids) > 100 or any(type(i) is not int for i in ids):
                raise ValueError("Выбери до 100 треков")
            return jsonify(queued=queue.enqueue(ids))

    @api.get("/jobs")
    def status():
        queue = jobs()
        return jsonify(
            counts=queue.summary(),
            recent=[
                {
                    "track": public(row),
                    "state": row["state"],
                    "provider": row["provider"],
                    "reason": row["reason"],
                }
                for row in queue.recent()
            ],
        )

    return api
