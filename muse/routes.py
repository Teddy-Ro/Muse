"""HTTP interface for interactive search, instant online play, and the persistent queue."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict

import requests
from flask import Blueprint, Response, abort, current_app, jsonify, request, stream_with_context
from itsdangerous import BadSignature, URLSafeTimedSerializer

from engine import norm

from .matching import Download, Hit, Recording, Stream, Video, YtDlpAsset
from .network import HEADERS, ProviderError, Throttled
from .providers import DOWNLOAD_PROVIDERS
from .stream import (
    _HLS_PROTOCOLS,
    MIME_BY_EXT,
    _fetch_bytes,
    _parse_hls_manifest,
    resolve_stream_info,
)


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


def _collect_all_versions(queue, query: str) -> list[tuple[str, object]]:
    """Return distinct candidate versions across all enabled sources without collapsing identical artist+title."""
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

    out: list[tuple[str, object]] = []
    seen_refs: set[tuple[str, str]] = set()
    max_len = max((len(v) for v in per_source.values()), default=0)
    for idx in range(max_len):
        for name in targets:
            items = per_source.get(name, ())
            if idx >= len(items):
                continue
            hit = items[idx]
            ref_key = (name, str(hit.ref))
            if ref_key in seen_refs:
                continue
            seen_refs.add(ref_key)
            out.append((name, hit))
            if len(out) >= 30:
                return out
    return out


def _asset_hint(asset) -> dict | None:
    if isinstance(asset, YtDlpAsset):
        return {"kind": "ytdlp", "url": asset.url, "cover_url": asset.cover_url}
    if isinstance(asset, Video):
        return {"kind": "ytdlp", "url": f"https://music.youtube.com/watch?v={asset.video_id}", "cover_url": ""}
    if isinstance(asset, Stream):
        return {"kind": "stream", "url": asset.url, "share": asset.share}
    if isinstance(asset, Download):
        return {"kind": "download", "url": asset.url, "suffix": asset.suffix, "params": asset.params}
    return None


def _unpack_selection(raw_token: str):
    payload = selection().loads(str(raw_token), max_age=3600)
    if isinstance(payload, list) and len(payload) == 5:
        src, query, ref, song, hint = payload
        return src, query, ref, song, hint
    src, query, ref, song = payload
    return src, query, ref, song, None


def _reconstruct_hit(source: str, ref: str, song_dict: dict, hint: dict | None, *, for_audio: bool = False):
    rec = Recording(
        artist=str(song_dict.get("artist") or ""),
        title=str(song_dict.get("title") or ""),
        duration=int(song_dict.get("duration") or 0),
        album=str(song_dict.get("album") or ""),
        cover_url=str(song_dict.get("cover_url") or ""),
    )
    if isinstance(hint, dict):
        kind = hint.get("kind")
        if kind == "ytdlp" and hint.get("url"):
            return Hit(rec, ref, YtDlpAsset(str(hint["url"]), str(hint.get("cover_url") or rec.cover_url)))
        if kind == "stream" and hint.get("url"):
            return Hit(rec, ref, Stream(str(hint["url"]), str(hint.get("share") or "")))
        if kind == "download" and hint.get("url"):
            return Hit(rec, ref, Download(str(hint["url"]), str(hint.get("suffix") or ".mp3"), hint.get("params")))
    if source in ("ytmusic", "ytsearch", "youtube") and ref and len(ref) == 11:
        url = f"https://music.youtube.com/watch?v={ref}"
        return Hit(rec, ref, YtDlpAsset(url, rec.cover_url) if for_audio else Video(ref))
    if source == "soundcloud" and ref.startswith("https://"):
        return Hit(rec, ref, YtDlpAsset(ref, rec.cover_url))
    return None


def _resolve_hit(queue, source: str, query: str, ref: str, song_dict: dict, hint: dict | None, *, for_audio: bool = False):
    hit = None
    if source in queue.enabled():
        try:
            hits = queue.catalogue.search(source, query)
            hit = next((h for h in hits if h.ref == ref), None)
        except (ProviderError, Throttled):
            hit = None
    if hit is not None and for_audio and isinstance(hit.asset, Video):
        rec = hit.song
        return Hit(rec, hit.ref, YtDlpAsset(f"https://music.youtube.com/watch?v={hit.asset.video_id}", rec.cover_url))
    if hit is not None:
        return hit
    return _reconstruct_hit(source, ref, song_dict, hint, for_audio=for_audio)


def source_routes(jobs, public, body):
    api = Blueprint("sources", __name__, url_prefix="/api/sources")

    @api.post("/search")
    def search():
        queue = jobs()
        data = body()
        source = str(data.get("source") or "all")
        query = str(data.get("query") or "").strip()[:600]
        dedup = bool(data.get("dedup", True))
        if not query:
            raise ValueError("Введи название")
        if source == "all":
            if not queue.enabled():
                raise ValueError("Разреши хотя бы один источник в настройках")
            pairs = _merge_global_results(queue, query) if dedup else _collect_all_versions(queue, query)
        else:
            if source not in queue.enabled():
                raise ValueError("Введи название и разреши источник в настройках")
            pairs = [(source, hit) for hit in queue.catalogue.search(source, query)[:25]]

        song_dicts = [asdict(hit.song) for _, hit in pairs]
        lib_map = _lookup_in_library(queue.db, song_dicts)
        rows = []
        for (src, hit), song in zip(pairs, song_dicts, strict=False):
            token = selection().dumps([src, query, hit.ref, song, _asset_hint(hit.asset)])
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
            source, query, ref, song, _hint = _unpack_selection(body()["token"])
        except BadSignature:
            raise ValueError("Обнови результаты поиска") from None
        tid, count = jobs().add_selection(source, query, ref, song)
        return jsonify(id=tid, queued=count)

    @api.post("/like")
    def like_search_hit():
        data = body()
        try:
            source, query, ref, song, _hint = _unpack_selection(data["token"])
        except BadSignature:
            raise ValueError("Обнови результаты поиска") from None
        queue = jobs()
        tid, count = queue.like_selection(source, query, ref, song, unlike=bool(data.get("unlike")))
        row = queue.db.execute("select * from tracks where id=?", (tid,)).fetchone()
        return jsonify(id=tid, queued=count, track=public(row))

    @api.post("/play")
    def play_search_hit():
        try:
            source, query, ref, song, hint = _unpack_selection(body()["token"])
        except BadSignature:
            raise ValueError("Обнови результаты поиска") from None
        queue = jobs()
        tid = queue.upsert_hit(source, song)
        preferred = None
        hit = _resolve_hit(queue, source, query, ref, song, hint, for_audio=True)
        dl_src = "ytmusic" if source == "youtube" and isinstance(hit.asset if hit else None, YtDlpAsset) else source
        if hit is not None and (dl_src in DOWNLOAD_PROVIDERS or isinstance(hit.asset, YtDlpAsset)):
            preferred = (dl_src, hit)
        ready, is_streaming = queue.ensure_stream(tid, preferred=preferred, wait_complete=False)
        row = queue.db.execute("select * from tracks where id=?", (tid,)).fetchone()
        return jsonify(id=tid, ready=ready, streaming=is_streaming, track=public(row))

    @api.get("/preview")
    def preview_search_hit():
        token = str(request.args.get("token") or "").strip()
        if not token:
            raise ValueError("Обнови результаты поиска")
        try:
            source, query, ref, song, hint = _unpack_selection(token)
        except BadSignature:
            raise ValueError("Обнови результаты поиска") from None
        queue = jobs()
        if source not in queue.enabled():
            raise ValueError("Разреши этот источник в настройках")
        hit = _resolve_hit(queue, source, query, ref, song, hint, for_audio=True)
        if hit is None:
            abort(404)

        asset = hit.asset
        resp_headers = {"Accept-Ranges": "none", "Cache-Control": "private, no-store"}

        if isinstance(asset, YtDlpAsset):
            try:
                info = resolve_stream_info(asset)
            except ProviderError as exc:
                raise ValueError(str(exc)) from None
            mime = MIME_BY_EXT.get(info["ext"], "audio/mpeg")
            hdrs = info.get("headers") or HEADERS
            if info["protocol"] in _HLS_PROTOCOLS:
                try:
                    manifest = _fetch_bytes(info["url"], hdrs, timeout=(4, 10)).decode("utf-8", "replace")
                except (OSError, ProviderError) as exc:
                    raise ValueError(str(exc)) from None
                init_url, segments = _parse_hls_manifest(info["url"], manifest)
                if not segments:
                    abort(404)

                def iter_hls():
                    if init_url:
                        yield _fetch_bytes(init_url, hdrs, timeout=(4, 15))
                    for seg_url in segments[:24]:
                        yield _fetch_bytes(seg_url, hdrs, timeout=(4, 15))

                return Response(stream_with_context(iter_hls()), mimetype=mime, headers=resp_headers)

            upstream = requests.get(info["url"], headers=hdrs, stream=True, timeout=(5, 15))
            if upstream.status_code != 200:
                upstream.close()
                abort(404)

            def iter_http():
                try:
                    for chunk in upstream.iter_content(64 * 1024):
                        if chunk:
                            yield chunk
                finally:
                    upstream.close()

            return Response(stream_with_context(iter_http()), mimetype=mime, headers=resp_headers)

        if isinstance(asset, (Download, Stream)):
            req_kwargs = {"headers": HEADERS, "stream": True, "timeout": (5, 15)}
            if isinstance(asset, Download):
                req_kwargs["params"] = asset.params
                req_kwargs["allow_redirects"] = False
            upstream = requests.get(asset.url, **req_kwargs)
            if upstream.status_code != 200:
                upstream.close()
                abort(404)
            default_mime = (
                MIME_BY_EXT.get(asset.suffix.lower(), "application/octet-stream")
                if isinstance(asset, Download)
                else "audio/mpeg"
            )
            mime = upstream.headers.get("Content-Type", "").split(";", 1)[0].strip() or default_mime

            def iter_direct():
                try:
                    for chunk in upstream.iter_content(64 * 1024):
                        if chunk:
                            yield chunk
                finally:
                    upstream.close()

            return Response(stream_with_context(iter_direct()), mimetype=mime, headers=resp_headers)

        abort(404)

    @api.post("/replace")
    def replace_version():
        data = body()
        tid = data.get("id")
        if type(tid) is not int or tid <= 0:
            raise ValueError("Укажи трек")
        try:
            source, query, ref, song, hint = _unpack_selection(data["token"])
        except BadSignature:
            raise ValueError("Обнови результаты поиска") from None
        queue = jobs()
        if not queue.db.execute("select 1 from tracks where id=?", (tid,)).fetchone():
            abort(404)
        fallback_hit = _resolve_hit(queue, source, query, ref, song, hint, for_audio=True)
        tid, ready, is_streaming = queue.replace_version(
            tid, source, query, ref, song, fallback_hit=fallback_hit
        )
        queued = int(
            bool(
                queue.db.execute(
                    "select 1 from source_jobs where tid=? and state='pending'", (tid,)
                ).fetchone()
            )
        )
        row = queue.db.execute("select * from tracks where id=?", (tid,)).fetchone()
        return jsonify(
            id=tid,
            ready=ready,
            streaming=is_streaming,
            queued=queued,
            track=public(row),
        )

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
