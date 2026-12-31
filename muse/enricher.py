"""Polite background metadata, tag, similarity-graph, and discovery-pool enricher."""

import json
import logging
import math
import os
import re
import sqlite3
import threading
import time
from functools import partial
from pathlib import Path

import requests
from ytmusicapi import YTMusic
from ytmusicapi.exceptions import YTMusicError

from engine import clamp, norm
from library import _match_recording, clean_artist, clean_title, metadata

from .covers import COVER_EXTS, album_cover_key, album_cover_path, cover_path, save_album_cover_url
from .network import HEADERS

log = logging.getLogger(__name__)

LB_API = "https://api.listenbrainz.org/1"
LB_LABS = "https://labs.api.listenbrainz.org"
LASTFM_API = "https://ws.audioscrobbler.com/2.0/"
LB_ALGORITHM = "session_based_days_9000_session_300_contribution_5_threshold_15_limit_50_skip_30"

_VIDEO_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{11}$")
_REQUEST_TIMEOUT = (4, 10)
_REQUEST_DELAY = 0.25
_MAX_META_BATCH = 50
_MAX_CANDIDATES_PER_SOURCE = 25
DEFAULT_CANDIDATE_TARGET_POOL = 12_000

ENRICH_SCHEMA = """
create table if not exists track_tags(
    tid integer references tracks(id) on delete cascade,
    tag text not null,
    weight real not null,
    source text not null,
    primary key(tid, tag, source)
);
create index if not exists idx_track_tags_tag on track_tags(tag);

create table if not exists artist_links(
    seed_artist text not null,
    cand_artist text not null,
    strength real not null,
    source text not null,
    primary key(seed_artist, cand_artist, source)
);
create index if not exists idx_artist_links_cand on artist_links(cand_artist);

create table if not exists embeddings(
    tid integer primary key references tracks(id) on delete cascade,
    model text not null,
    dim integer not null,
    vec blob,
    mood_vec blob,
    map_x real,
    map_y real,
    cluster_id integer,
    updated real not null
);
create index if not exists idx_embeddings_cluster on embeddings(cluster_id);

create table if not exists clusters(
    id integer primary key,
    name text not null,
    user_named integer default 0,
    tags text default '[]',
    mood text default '{}',
    centroid blob,
    updated real not null
);

create table if not exists enrich_state(
    tid integer primary key references tracks(id) on delete cascade,
    mbid_at real default 0,
    meta_at real default 0,
    links_at real default 0,
    audio_at real default 0
);

create table if not exists bandit_state(
    k text primary key,
    value text not null,
    updated real not null
);
"""


class _RateLimited(Exception):
    def __init__(self, seconds: float = 5.0):
        super().__init__(f"rate limited for {seconds}s")
        self.seconds = seconds


class _RequestFailed(Exception):
    pass


class _AuthError(_RequestFailed):
    pass


def _has_table(db: sqlite3.Connection, name: str) -> bool:
    row = db.execute(
        "select 1 from sqlite_master where type='table' and name=?", (name,)
    ).fetchone()
    return row is not None


def _has_column(db: sqlite3.Connection, table: str, column: str) -> bool:
    return any(row[1] == column for row in db.execute(f"pragma table_info({table})"))


def ensure_schema(db: sqlite3.Connection) -> None:
    """Create enrichment tables and idempotently add tracks.candidate if missing."""
    db.executescript(ENRICH_SCHEMA)
    track_cols = {row[1] for row in db.execute("pragma table_info(tracks)")}
    if track_cols:
        if "candidate" not in track_cols:
            db.execute("alter table tracks add column candidate integer default 0")
        db.execute("create index if not exists idx_tracks_candidate on tracks(candidate)")
        db.commit()


def _load_permissions(db: sqlite3.Connection) -> dict:
    if not _has_table(db, "settings"):
        return {}
    row = db.execute("select value from settings where k='permissions'").fetchone()
    if not row:
        return {}
    try:
        data = json.loads(row[0])
        return data if isinstance(data, dict) else {}
    except (TypeError, ValueError):
        return {}


def _enrichment_allowed(perms: dict) -> bool:
    if perms.get("listenbrainz") or perms.get("enrichment"):
        return True
    if os.getenv("LASTFM_API_KEY") and perms.get("lastfm"):
        return True
    return False


def enrich_status(db: sqlite3.Connection) -> dict:
    """Return enrichment progress and coverage counts."""
    has_candidate = _has_column(db, "tracks", "candidate")
    has_state = _has_table(db, "enrich_state")
    cand_expr = "coalesce(candidate, 0)" if has_candidate else "0"
    cand_t = "coalesce(t.candidate, 0)" if has_candidate else "0"

    row = db.execute(
        f"""select
            count(*) as total,
            sum(case when {cand_expr} = 0 then 1 else 0 end) as library,
            sum(case when {cand_expr} = 1 then 1 else 0 end) as candidates,
            sum(case when coalesce(json_extract(meta, '$.mbid'), '') != '' then 1 else 0 end) as with_mbid
        from tracks"""
    ).fetchone()

    total = int(row[0] or 0)
    library = int(row[1] or 0)
    candidates = int(row[2] or 0)
    with_mbid = int(row[3] or 0)

    with_tags = (
        int(db.execute("select count(distinct tid) from track_tags").fetchone()[0] or 0)
        if _has_table(db, "track_tags")
        else 0
    )
    with_links = (
        int(db.execute("select count(distinct seed) from links").fetchone()[0] or 0)
        if _has_table(db, "links")
        else 0
    )
    with_embeddings = (
        int(db.execute("select count(*) from embeddings").fetchone()[0] or 0)
        if _has_table(db, "embeddings")
        else 0
    )

    if has_state:
        pending_mbid = int(
            db.execute(
                f"""select count(*) from tracks t
                left join enrich_state e on e.tid = t.id
                where {cand_t} = 0
                  and not t.disliked and not t.reported
                  and coalesce(json_extract(t.meta, '$.mbid'), '') = ''
                  and coalesce(e.mbid_at, 0) = 0"""
            ).fetchone()[0]
            or 0
        )
        pending_meta = int(
            db.execute(
                """select count(*) from tracks t
                left join enrich_state e on e.tid = t.id
                where not t.disliked and not t.reported
                  and coalesce(json_extract(t.meta, '$.mbid'), '') != ''
                  and coalesce(e.meta_at, 0) = 0"""
            ).fetchone()[0]
            or 0
        )
        pending_links = int(
            db.execute(
                f"""select count(*) from tracks t
                left join enrich_state e on e.tid = t.id
                where {cand_t} = 0
                  and not t.disliked and not t.reported
                  and coalesce(e.links_at, 0) = 0"""
            ).fetchone()[0]
            or 0
        )
    else:
        pending_mbid = int(
            db.execute(
                f"""select count(*) from tracks t
                where {cand_t} = 0
                  and not t.disliked and not t.reported
                  and coalesce(json_extract(t.meta, '$.mbid'), '') = ''"""
            ).fetchone()[0]
            or 0
        )
        pending_meta = int(
            db.execute(
                """select count(*) from tracks t
                where not t.disliked and not t.reported
                  and coalesce(json_extract(t.meta, '$.mbid'), '') != ''"""
            ).fetchone()[0]
            or 0
        )
        pending_links = int(
            db.execute(
                f"""select count(*) from tracks t
                where {cand_t} = 0
                  and not t.disliked and not t.reported"""
            ).fetchone()[0]
            or 0
        )

    return {
        "total": total,
        "library": library,
        "candidates": candidates,
        "with_mbid": with_mbid,
        "with_tags": with_tags,
        "with_links": with_links,
        "with_embeddings": with_embeddings,
        "pending_mbid": pending_mbid,
        "pending_meta": pending_meta,
        "pending_links": pending_links,
    }


def _sleep(seconds: float) -> None:
    if seconds > 0:
        time.sleep(seconds)


def _respect_rate_limit(response) -> None:
    if response.status_code == 429:
        retry = response.headers.get("Retry-After") or response.headers.get("X-RateLimit-Reset-In") or ""
        try:
            wait = max(1.0, min(60.0, float(retry)))
        except ValueError:
            wait = 5.0
        raise _RateLimited(wait)
    rem = response.headers.get("X-RateLimit-Remaining")
    reset = response.headers.get("X-RateLimit-Reset-In")
    if rem is not None and str(rem).isdigit() and int(rem) <= 1 and reset:
        try:
            _sleep(min(5.0, max(0.0, float(reset))))
        except ValueError:
            pass


def _http_get_json(url: str, params: dict | None = None, *, headers: dict | None = None):
    req_headers = {**HEADERS, **headers} if headers else HEADERS
    try:
        with requests.get(
            url, params=params, headers=req_headers, timeout=_REQUEST_TIMEOUT, allow_redirects=False
        ) as resp:
            _respect_rate_limit(resp)
            if resp.status_code in (401, 403):
                raise _AuthError(f"HTTP {resp.status_code}")
            if resp.status_code in (204, 400, 404):
                return None
            if resp.status_code != 200:
                raise _RequestFailed(f"HTTP {resp.status_code}")
            try:
                return resp.json()
            except ValueError:
                return None
    except (_RateLimited, _AuthError):
        raise
    except (requests.RequestException, OSError) as exc:
        raise _RequestFailed(str(exc)) from exc


def _http_post_json(url: str, payload: dict):
    try:
        with requests.post(
            url, json=payload, headers=HEADERS, timeout=_REQUEST_TIMEOUT, allow_redirects=False
        ) as resp:
            _respect_rate_limit(resp)
            if resp.status_code in (204, 400, 404):
                return None
            if resp.status_code != 200:
                raise _RequestFailed(f"HTTP {resp.status_code}")
            try:
                return resp.json()
            except ValueError:
                return None
    except _RateLimited:
        raise
    except (requests.RequestException, OSError) as exc:
        raise _RequestFailed(str(exc)) from exc


def _parse_year(raw) -> int | None:
    if isinstance(raw, int) and 1900 <= raw <= 2100:
        return raw
    s = str(raw or "").strip()
    if len(s) >= 4 and s[:4].isdigit():
        y = int(s[:4])
        if 1900 <= y <= 2100:
            return y
    return None


def _parse_duration_str(raw) -> int:
    if isinstance(raw, (int, float)) and raw > 0:
        return int(round(raw))
    s = str(raw or "").strip()
    if not s or ":" not in s:
        return 0
    parts = s.split(":")
    if not all(p.isdigit() for p in parts):
        return 0
    total = 0
    for p in parts:
        total = total * 60 + int(p)
    return total


def _clean_tag(raw: str) -> str:
    tag = norm(str(raw or ""))
    if len(tag) < 2 or len(tag) > 60:
        return ""
    return tag


def _merge_meta(db: sqlite3.Connection, tid: int, current_raw: str, updates: dict) -> None:
    if not updates:
        return
    try:
        meta = json.loads(current_raw or "{}")
        if not isinstance(meta, dict):
            meta = {}
    except ValueError:
        meta = {}
    changed = False
    for k, v in updates.items():
        if v is None or v == "":
            continue
        if meta.get(k) != v:
            meta[k] = v
            changed = True
    if changed:
        db.execute("update tracks set meta=? where id=?", (json.dumps(meta, ensure_ascii=False), tid))


def _mark_state(db: sqlite3.Connection, tid: int, column: str, now: float) -> None:
    db.execute(
        f"""insert into enrich_state(tid, {column}) values(?, ?)
        on conflict(tid) do update set {column}=excluded.{column}""",
        (tid, now),
    )


def _upsert_candidate(db: sqlite3.Connection, data: dict) -> tuple[int | None, bool]:
    """Insert a newly discovered track with candidate=1, or merge meta into an existing track."""
    artist = str(data.get("artist") or "").strip()[:300]
    title = str(data.get("title") or "").strip()[:300]
    if not artist or not title:
        return None, False
    key = norm(artist) + "\n" + norm(title)
    m = metadata(data)
    existing = db.execute("select id, meta from tracks where key=?", (key,)).fetchone()
    if existing:
        tid, raw_meta = existing[0], existing[1]
        if m:
            try:
                cur = json.loads(raw_meta or "{}")
                if not isinstance(cur, dict):
                    cur = {}
            except ValueError:
                cur = {}
            # Only fill missing metadata fields on existing tracks; never overwrite user/library flags.
            patch = {k: v for k, v in m.items() if k not in cur or not cur[k]}
            if patch:
                cur.update(patch)
                db.execute("update tracks set meta=? where id=?", (json.dumps(cur, ensure_ascii=False), tid))
        return int(tid), False

    row = db.execute(
        """insert into tracks(artist, title, key, meta, origin, path, stream, candidate)
        values(?, ?, ?, ?, 'discovery', '', '', 1)
        returning id""",
        (artist, title, key, json.dumps(m, ensure_ascii=False)),
    ).fetchone()
    return int(row[0]), True


def _upsert_link(db: sqlite3.Connection, seed_id: int, cand_id: int, strength: float) -> bool:
    if seed_id == cand_id:
        return False
    val = round(clamp(strength), 4)
    if val <= 0:
        return False
    db.execute(
        """insert into links(seed, candidate, strength) values(?, ?, ?)
        on conflict(seed, candidate) do update set strength=max(links.strength, excluded.strength)""",
        (seed_id, cand_id, val),
    )
    return True


def _upsert_artist_link(
    db: sqlite3.Connection, seed_artist: str, cand_artist: str, strength: float, source: str
) -> bool:
    sa_raw, ca = norm(seed_artist), norm(cand_artist)
    sa_clean = norm(clean_artist(seed_artist))
    seeds = {s for s in (sa_raw, sa_clean) if s and s != ca}
    if not seeds or not ca:
        return False
    val = round(clamp(strength), 4)
    if val <= 0:
        return False
    for sa in seeds:
        db.execute(
            """insert into artist_links(seed_artist, cand_artist, strength, source) values(?, ?, ?, ?)
            on conflict(seed_artist, cand_artist, source)
            do update set strength=max(artist_links.strength, excluded.strength)""",
            (sa, ca, val, source),
        )
    return True


def _lookup_mbid(artist: str, title: str, q_artist: str, q_title: str) -> dict | None:
    token = (os.getenv("LISTENBRAINZ_TOKEN") or "").strip()
    if token:
        try:
            data = _http_get_json(
                f"{LB_API}/metadata/lookup/",
                {"artist_name": q_artist, "recording_name": q_title},
                headers={"Authorization": f"Token {token}"},
            )
            if isinstance(data, dict) and data.get("recording_mbid"):
                return data
        except _AuthError as exc:
            log.warning("ListenBrainz token lookup rejected (%s); falling back to public search", exc)

    hits = _http_get_json(
        f"{LB_LABS}/recording-search/json",
        {"query": f"{q_artist} {q_title}".strip()},
    )
    if isinstance(hits, list) and hits:
        return _match_recording(hits, artist, title)
    return None


def _pass_mbid(db: sqlite3.Connection, limit: int, stats: dict) -> None:
    rows = db.execute(
        """select t.id, t.artist, t.title, t.meta
        from tracks t
        left join enrich_state e on e.tid = t.id
        where coalesce(t.candidate, 0) = 0
          and not t.disliked and not t.reported
          and coalesce(json_extract(t.meta, '$.mbid'), '') = ''
          and coalesce(e.mbid_at, 0) = 0
        order by t.liked desc, t.plays desc, t.id desc
        limit ?""",
        (limit,),
    ).fetchall()

    if len(rows) < limit:
        extra = db.execute(
            """select t.id, t.artist, t.title, t.meta
            from tracks t
            left join enrich_state e on e.tid = t.id
            left join links l on l.candidate = t.id
            where coalesce(t.candidate, 0) = 1
              and not t.disliked and not t.reported
              and coalesce(json_extract(t.meta, '$.mbid'), '') = ''
              and coalesce(e.mbid_at, 0) = 0
            group by t.id
            order by coalesce(sum(l.strength), 0) desc, t.id desc
            limit ?""",
            (limit - len(rows),),
        ).fetchall()
        rows = [*rows, *extra]

    for idx, row in enumerate(rows):
        tid, artist, title, raw_meta = row[0], row[1], row[2], row[3]
        q_artist = clean_artist(artist) or artist
        q_title = clean_title(title) or title
        if idx > 0:
            _sleep(_REQUEST_DELAY)
        try:
            data = _lookup_mbid(artist, title, q_artist, q_title)
        except _RateLimited as exc:
            log.warning("ListenBrainz MBID lookup throttled: %s", exc)
            stats["errors"] += 1
            break
        except _RequestFailed as exc:
            log.warning("ListenBrainz MBID lookup failed for track %s: %s", tid, exc)
            stats["errors"] += 1
            continue

        now = time.time()
        updates = {}
        if isinstance(data, dict) and data.get("recording_mbid"):
            updates["mbid"] = str(data["recording_mbid"])[:300]
            artist_mbids = data.get("artist_mbids") or data.get("artist_credit_mbids") or []
            if isinstance(artist_mbids, list) and artist_mbids and artist_mbids[0]:
                updates["artist_mbid"] = str(artist_mbids[0])[:300]
            try:
                cur_meta = json.loads(raw_meta or "{}")
            except ValueError:
                cur_meta = {}
            if data.get("release_name") and not cur_meta.get("album"):
                updates["album"] = str(data["release_name"])[:300]
            stats["mbid"] += 1

        with db:
            if updates:
                _merge_meta(db, tid, raw_meta, updates)
            _mark_state(db, tid, "mbid_at", now)


def _extract_lb_tags(tag_block: dict) -> tuple[dict[str, float], list[str]]:
    if not isinstance(tag_block, dict):
        return {}, []
    weights: dict[str, float] = {}
    genre_scores: dict[str, float] = {}
    group_scales = (("recording", 1.0), ("release_group", 0.75), ("artist", 0.6))
    for group_name, scale in group_scales:
        items = tag_block.get(group_name)
        if not isinstance(items, list) or not items:
            continue
        counts = []
        for item in items:
            if isinstance(item, dict):
                c = item.get("count")
                counts.append(max(1.0, float(c)) if isinstance(c, (int, float)) and c > 0 else 1.0)
        peak = max(counts) if counts else 1.0
        for item in items:
            if not isinstance(item, dict):
                continue
            tag = _clean_tag(item.get("tag") or "")
            if not tag:
                continue
            raw_count = item.get("count")
            c = max(1.0, float(raw_count)) if isinstance(raw_count, (int, float)) and raw_count > 0 else 1.0
            w = max(0.05, min(1.0, (c / peak) * scale))
            if w > weights.get(tag, 0.0):
                weights[tag] = round(w, 4)
            if item.get("genre_mbid") and w > genre_scores.get(tag, 0.0):
                genre_scores[tag] = w

    if genre_scores:
        top_genres = [t for t, _ in sorted(genre_scores.items(), key=lambda x: x[1], reverse=True)[:4]]
    else:
        top_genres = [t for t, _ in sorted(weights.items(), key=lambda x: x[1], reverse=True)[:4]]
    return weights, top_genres


def _popularity_score(entry: dict) -> float | None:
    if not isinstance(entry, dict):
        return None
    users = entry.get("total_user_count")
    listens = entry.get("total_listen_count")
    if isinstance(users, (int, float)) and users > 0:
        return round(clamp(math.log1p(users) / math.log1p(10000)), 4)
    if isinstance(listens, (int, float)) and listens > 0:
        return round(clamp(math.log1p(listens) / math.log1p(100000)), 4)
    return None


def _pass_metadata(db: sqlite3.Connection, limit: int, stats: dict) -> None:
    rows = db.execute(
        """select t.id, t.meta, json_extract(t.meta, '$.mbid') as mbid
        from tracks t
        left join enrich_state e on e.tid = t.id
        where not t.disliked and not t.reported
          and coalesce(json_extract(t.meta, '$.mbid'), '') != ''
          and coalesce(e.meta_at, 0) = 0
        order by coalesce(t.candidate, 0) asc, t.liked desc, t.plays desc, t.id desc
        limit ?""",
        (limit,),
    ).fetchall()
    if not rows:
        return

    for start in range(0, len(rows), _MAX_META_BATCH):
        chunk = rows[start : start + _MAX_META_BATCH]
        mbids = [str(r[2]).strip() for r in chunk if r[2]]
        if not mbids:
            continue
        if start > 0:
            _sleep(_REQUEST_DELAY)

        try:
            meta_resp = _http_get_json(
                f"{LB_API}/metadata/recording/",
                {"recording_mbids": ",".join(mbids), "inc": "artist tag release"},
            )
        except _RateLimited as exc:
            log.warning("ListenBrainz batch metadata throttled: %s", exc)
            stats["errors"] += 1
            break
        except _RequestFailed as exc:
            log.warning("ListenBrainz batch metadata failed: %s", exc)
            stats["errors"] += 1
            continue

        pop_map: dict[str, dict] = {}
        try:
            _sleep(_REQUEST_DELAY)
            pop_resp = _http_post_json(f"{LB_API}/popularity/recording", {"recording_mbids": mbids})
            if isinstance(pop_resp, list):
                for item in pop_resp:
                    if isinstance(item, dict) and item.get("recording_mbid"):
                        pop_map[str(item["recording_mbid"])] = item
            elif isinstance(pop_resp, dict):
                for k, v in pop_resp.items():
                    if isinstance(v, dict):
                        pop_map[str(k)] = v
        except _RateLimited as exc:
            log.warning("ListenBrainz popularity throttled: %s", exc)
            stats["errors"] += 1
        except _RequestFailed as exc:
            log.warning("ListenBrainz popularity failed: %s", exc)
            stats["errors"] += 1

        meta_dict = meta_resp if isinstance(meta_resp, dict) else {}
        now = time.time()
        with db:
            for row in chunk:
                tid, raw_meta, mbid = row[0], row[1], str(row[2]).strip()
                try:
                    cur_meta = json.loads(raw_meta or "{}")
                    if not isinstance(cur_meta, dict):
                        cur_meta = {}
                except ValueError:
                    cur_meta = {}

                rec_info = meta_dict.get(mbid)
                updates: dict = {}
                if isinstance(rec_info, dict):
                    release = rec_info.get("release") or {}
                    if isinstance(release, dict):
                        year = _parse_year(release.get("year") or release.get("date"))
                        if year and not cur_meta.get("year"):
                            updates["year"] = year
                        rel_name = str(release.get("name") or "").strip()[:300]
                        if rel_name and not cur_meta.get("album"):
                            updates["album"] = rel_name

                    recording = rec_info.get("recording") or {}
                    if isinstance(recording, dict):
                        length_ms = recording.get("length")
                        if isinstance(length_ms, (int, float)) and length_ms > 0 and not cur_meta.get("duration"):
                            updates["duration"] = int(round(length_ms / 1000.0))

                    artist_info = rec_info.get("artist") or {}
                    if isinstance(artist_info, dict):
                        artists_list = artist_info.get("artists") or []
                        if (
                            isinstance(artists_list, list)
                            and artists_list
                            and isinstance(artists_list[0], dict)
                            and artists_list[0].get("artist_mbid")
                        ):
                            updates["artist_mbid"] = str(artists_list[0]["artist_mbid"])[:300]

                    tags, top_genres = _extract_lb_tags(rec_info.get("tag") or {})
                    for tag, weight in tags.items():
                        db.execute(
                            """insert or replace into track_tags(tid, tag, weight, source)
                            values(?, ?, ?, 'listenbrainz')""",
                            (tid, tag, weight),
                        )
                        stats["tags"] += 1
                    if top_genres and not cur_meta.get("genre"):
                        updates["genre"] = ", ".join(top_genres)[:300]

                pop_val = _popularity_score(pop_map.get(mbid))
                if pop_val is not None:
                    updates["popularity"] = pop_val

                if updates:
                    _merge_meta(db, tid, raw_meta, updates)
                _mark_state(db, tid, "meta_at", now)
                stats["meta"] += 1


def _has_artist_links(db: sqlite3.Connection, artist: str, source: str) -> bool:
    row = db.execute(
        "select 1 from artist_links where seed_artist=? and source=? limit 1",
        (norm(artist), source),
    ).fetchone()
    return row is not None


def _enrich_links_listenbrainz(
    db: sqlite3.Connection, tid: int, artist: str, meta: dict, mbid_at: float, stats: dict
) -> bool:
    """Return True if ListenBrainz succeeded (or nothing to fetch), False on transient failure."""
    mbid = str(meta.get("mbid") or "").strip()
    artist_mbid = str(meta.get("artist_mbid") or "").strip()
    if not mbid and not artist_mbid:
        return bool(mbid_at)

    ok = True
    if mbid:
        try:
            rows = _http_get_json(
                f"{LB_LABS}/similar-recordings/json",
                {"recording_mbids": mbid, "algorithm": LB_ALGORITHM},
            )
            if isinstance(rows, list) and rows:
                peak = max([1.0] + [float(x.get("score") or 0) for x in rows if isinstance(x, dict)])
                with db:
                    for item in rows[:_MAX_CANDIDATES_PER_SOURCE]:
                        if not isinstance(item, dict):
                            continue
                        rec_mbid = str(item.get("recording_mbid") or "").strip()
                        c_artist = str(item.get("artist_credit_name") or "").strip()
                        c_title = str(item.get("recording_name") or "").strip()
                        if not c_artist or not c_title:
                            continue
                        strength = float(item.get("score") or 0) / peak
                        payload = {"artist": c_artist, "title": c_title}
                        if rec_mbid:
                            payload["mbid"] = rec_mbid
                        if item.get("release_name"):
                            payload["album"] = item["release_name"]
                        cid, created = _upsert_candidate(db, payload)
                        if created:
                            stats["candidates"] += 1
                        if cid and _upsert_link(db, tid, cid, strength):
                            stats["links"] += 1
        except (_RateLimited, _RequestFailed) as exc:
            log.warning("ListenBrainz similar-recordings failed for track %s: %s", tid, exc)
            stats["errors"] += 1
            ok = False

    if artist_mbid and not _has_artist_links(db, artist, "listenbrainz"):
        _sleep(_REQUEST_DELAY)
        try:
            arows = _http_get_json(
                f"{LB_LABS}/similar-artists/json",
                {"artist_mbids": artist_mbid, "algorithm": LB_ALGORITHM},
            )
            if isinstance(arows, list) and arows:
                peak = max([1.0] + [float(x.get("score") or 0) for x in arows if isinstance(x, dict)])
                with db:
                    for item in arows[:_MAX_CANDIDATES_PER_SOURCE]:
                        if not isinstance(item, dict):
                            continue
                        cand_name = str(item.get("name") or item.get("artist_name") or "").strip()
                        if not cand_name:
                            continue
                        strength = float(item.get("score") or 0) / peak
                        if _upsert_artist_link(db, artist, cand_name, strength, "listenbrainz"):
                            stats["artist_links"] += 1
        except (_RateLimited, _RequestFailed) as exc:
            log.warning("ListenBrainz similar-artists failed for artist %s: %s", artist, exc)
            stats["errors"] += 1
            ok = False

    return ok


def _enrich_links_ytmusic(
    db: sqlite3.Connection, tid: int, artist: str, title: str, meta: dict, stats: dict
) -> bool:
    """Use ytmusicapi get_watch_playlist to expand candidate pool and links."""
    try:
        with requests.Session() as session:
            session.request = partial(session.request, timeout=_REQUEST_TIMEOUT)
            yt = YTMusic(requests_session=session)
            vid = str(meta.get("youtube") or "").strip()
            if not _VIDEO_ID_RE.fullmatch(vid):
                q = f"{clean_artist(artist) or artist} {clean_title(title) or title}"
                hits = yt.search(q, filter="songs", limit=3) or []
                vid = ""
                for h in hits:
                    cand_vid = str((h or {}).get("videoId") or "").strip()
                    if _VIDEO_ID_RE.fullmatch(cand_vid):
                        vid = cand_vid
                        break
            if not vid:
                return True
            playlist = yt.get_watch_playlist(videoId=vid, limit=_MAX_CANDIDATES_PER_SOURCE + 1) or {}
            items = playlist.get("tracks") or []
    except (YTMusicError, requests.RequestException, OSError, ValueError, TypeError, KeyError) as exc:
        log.warning("YTMusic watch playlist failed for track %s: %s", tid, exc)
        stats["errors"] += 1
        return False

    seed_key = norm(artist) + "\n" + norm(title)
    with db:
        rank_idx = 0
        for item in items:
            if not isinstance(item, dict):
                continue
            c_title = str(item.get("title") or "").strip()
            artists_raw = item.get("artists") or []
            if isinstance(artists_raw, list):
                c_artist = ", ".join(
                    str(a.get("name") or "").strip()
                    for a in artists_raw
                    if isinstance(a, dict) and a.get("name")
                )
            else:
                c_artist = str(artists_raw or "").strip()
            if not c_artist or not c_title:
                continue
            if norm(c_artist) + "\n" + norm(c_title) == seed_key:
                continue
            payload: dict = {"artist": c_artist, "title": c_title}
            c_vid = str(item.get("videoId") or "").strip()
            if _VIDEO_ID_RE.fullmatch(c_vid):
                payload["youtube"] = c_vid
            alb = item.get("album")
            if isinstance(alb, dict) and alb.get("name"):
                payload["album"] = str(alb["name"])
            elif isinstance(alb, str) and alb.strip():
                payload["album"] = alb.strip()
            dur = _parse_duration_str(item.get("length"))
            if dur > 0:
                payload["duration"] = dur
            strength = max(0.35, round(0.92 - 0.025 * rank_idx, 4))
            rank_idx += 1
            cid, created = _upsert_candidate(db, payload)
            if created:
                stats["candidates"] += 1
            if cid and _upsert_link(db, tid, cid, strength):
                stats["links"] += 1
            if _upsert_artist_link(db, artist, c_artist, strength * 0.7, "ytmusic"):
                stats["artist_links"] += 1
            if rank_idx >= _MAX_CANDIDATES_PER_SOURCE:
                break
    return True


def _as_list(val) -> list:
    if isinstance(val, list):
        return val
    if isinstance(val, dict):
        return [val]
    return []


def _enrich_lastfm(
    db: sqlite3.Connection, tid: int, artist: str, title: str, api_key: str, stats: dict
) -> bool:
    """Enrich track tags, similar tracks, and similar artists from Last.fm."""
    q_artist = clean_artist(artist) or artist
    q_title = clean_title(title) or title
    ok = True

    # 1. track.getTopTags
    try:
        resp = _http_get_json(
            LASTFM_API,
            {
                "method": "track.getTopTags",
                "artist": q_artist,
                "track": q_title,
                "api_key": api_key,
                "format": "json",
                "autocorrect": 1,
            },
        )
        tags = _as_list(((resp or {}).get("toptags") or {}).get("tag")) if isinstance(resp, dict) else []
        if tags:
            with db:
                for item in tags[:15]:
                    if not isinstance(item, dict):
                        continue
                    tag = _clean_tag(item.get("name") or "")
                    if not tag:
                        continue
                    try:
                        raw_count = float(item.get("count") or 0)
                    except (TypeError, ValueError):
                        raw_count = 0.0
                    weight = max(0.05, min(1.0, raw_count / 100.0)) if raw_count > 0 else 0.1
                    db.execute(
                        """insert or replace into track_tags(tid, tag, weight, source)
                        values(?, ?, ?, 'lastfm')""",
                        (tid, tag, round(weight, 4)),
                    )
                    stats["tags"] += 1
    except (_RateLimited, _RequestFailed) as exc:
        log.warning("Last.fm track.getTopTags failed for track %s: %s", tid, exc)
        stats["errors"] += 1
        ok = False

    # 2. track.getSimilar
    _sleep(_REQUEST_DELAY)
    try:
        resp = _http_get_json(
            LASTFM_API,
            {
                "method": "track.getSimilar",
                "artist": q_artist,
                "track": q_title,
                "api_key": api_key,
                "format": "json",
                "autocorrect": 1,
                "limit": _MAX_CANDIDATES_PER_SOURCE,
            },
        )
        sim_tracks = (
            _as_list(((resp or {}).get("similartracks") or {}).get("track"))
            if isinstance(resp, dict)
            else []
        )
        if sim_tracks:
            with db:
                for item in sim_tracks[:_MAX_CANDIDATES_PER_SOURCE]:
                    if not isinstance(item, dict):
                        continue
                    c_title = str(item.get("name") or "").strip()
                    a_obj = item.get("artist")
                    c_artist = (
                        str(a_obj.get("name") or "").strip()
                        if isinstance(a_obj, dict)
                        else str(a_obj or "").strip()
                    )
                    if not c_artist or not c_title:
                        continue
                    try:
                        strength = clamp(float(item.get("match") or 0.5))
                    except (TypeError, ValueError):
                        strength = 0.5
                    payload = {"artist": c_artist, "title": c_title}
                    if item.get("mbid"):
                        payload["mbid"] = str(item["mbid"])
                    cid, created = _upsert_candidate(db, payload)
                    if created:
                        stats["candidates"] += 1
                    if cid and _upsert_link(db, tid, cid, strength):
                        stats["links"] += 1
    except (_RateLimited, _RequestFailed) as exc:
        log.warning("Last.fm track.getSimilar failed for track %s: %s", tid, exc)
        stats["errors"] += 1
        ok = False

    # 3. artist.getSimilar
    if not _has_artist_links(db, artist, "lastfm"):
        _sleep(_REQUEST_DELAY)
        try:
            resp = _http_get_json(
                LASTFM_API,
                {
                    "method": "artist.getSimilar",
                    "artist": q_artist,
                    "api_key": api_key,
                    "format": "json",
                    "autocorrect": 1,
                    "limit": _MAX_CANDIDATES_PER_SOURCE,
                },
            )
            sim_artists = (
                _as_list(((resp or {}).get("similarartists") or {}).get("artist"))
                if isinstance(resp, dict)
                else []
            )
            if sim_artists:
                with db:
                    for item in sim_artists[:_MAX_CANDIDATES_PER_SOURCE]:
                        if not isinstance(item, dict):
                            continue
                        cand_name = str(item.get("name") or "").strip()
                        if not cand_name:
                            continue
                        try:
                            strength = clamp(float(item.get("match") or 0.5))
                        except (TypeError, ValueError):
                            strength = 0.5
                        if _upsert_artist_link(db, artist, cand_name, strength, "lastfm"):
                            stats["artist_links"] += 1
        except (_RateLimited, _RequestFailed) as exc:
            log.warning("Last.fm artist.getSimilar failed for artist %s: %s", artist, exc)
            stats["errors"] += 1
            ok = False

    return ok


def _pass_links(
    db: sqlite3.Connection,
    limit: int,
    *,
    lb_ok: bool,
    ytm_ok: bool,
    lfm_key: str,
    stats: dict,
) -> None:
    rows = db.execute(
        """select t.id, t.artist, t.title, t.meta, coalesce(e.mbid_at, 0) as mbid_at
        from tracks t
        left join enrich_state e on e.tid = t.id
        where coalesce(t.candidate, 0) = 0
          and not t.disliked and not t.reported
          and coalesce(e.links_at, 0) = 0
        order by t.liked desc, t.plays desc, t.id desc
        limit ?""",
        (limit,),
    ).fetchall()

    # 2nd-hop taste-centered expansion into candidate=1 pool up to CANDIDATE_TARGET_POOL (~12k)
    if len(rows) < limit:
        target_pool = max(
            0, int(os.getenv("CANDIDATE_TARGET_POOL", str(DEFAULT_CANDIDATE_TARGET_POOL)))
        )
        cur_cands = int(
            db.execute("select count(*) from tracks where coalesce(candidate, 0) = 1").fetchone()[0]
            or 0
        )
        if cur_cands < target_pool:
            hop_rows = db.execute(
                """select t.id, t.artist, t.title, t.meta, coalesce(e.mbid_at, 0) as mbid_at
                from tracks t
                join links l on l.candidate = t.id
                join tracks s on s.id = l.seed
                left join enrich_state e on e.tid = t.id
                where coalesce(t.candidate, 0) = 1
                  and not t.disliked and not t.reported
                  and coalesce(e.links_at, 0) = 0
                  and coalesce(s.candidate, 0) = 0
                  and not s.disliked
                group by t.id
                order by max(s.liked) desc, max(s.plays) desc, sum(l.strength) desc, t.id asc
                limit ?""",
                (limit - len(rows),),
            ).fetchall()
            rows = [*rows, *hop_rows]

    for idx, row in enumerate(rows):
        tid, artist, title, raw_meta, mbid_at = row[0], row[1], row[2], row[3], float(row[4] or 0)
        try:
            meta = json.loads(raw_meta or "{}")
            if not isinstance(meta, dict):
                meta = {}
        except ValueError:
            meta = {}

        if idx > 0:
            _sleep(_REQUEST_DELAY)

        any_ok = False
        if lb_ok:
            if _enrich_links_listenbrainz(db, tid, artist, meta, mbid_at, stats):
                any_ok = True
        if ytm_ok:
            if _enrich_links_ytmusic(db, tid, artist, title, meta, stats):
                any_ok = True
        if lfm_key:
            if _enrich_lastfm(db, tid, artist, title, lfm_key, stats):
                any_ok = True

        if any_ok:
            with db:
                _mark_state(db, tid, "links_at", time.time())


def _propagate_local_and_artist_tags(db: sqlite3.Connection, stats: dict) -> None:
    """Propagate meta.genre and artist-level folksonomy tags to already-checked tracks missing tags."""
    # 1. Seed track_tags from track meta.genre when a track has no tags yet
    genre_rows = db.execute(
        """select t.id, json_extract(t.meta, '$.genre')
        from tracks t
        left join track_tags tt on tt.tid = t.id
        where tt.tid is null
          and coalesce(json_extract(t.meta, '$.genre'), '') != ''
        limit 250"""
    ).fetchall()
    if genre_rows:
        with db:
            for tid, raw_genre in genre_rows:
                for idx, part in enumerate(re.split(r"[,;/]", str(raw_genre or ""))):
                    tag = _clean_tag(part)
                    if tag:
                        w = round(max(0.35, 0.85 - 0.1 * idx), 4)
                        db.execute(
                            "insert or ignore into track_tags(tid, tag, weight, source) values(?, ?, ?, 'meta')",
                            (int(tid), tag, w),
                        )
                        stats["tags"] += 1

    # 2. Propagate top artist tags to untagged tracks whose MBID/meta pass already finished
    untagged = db.execute(
        """select t.id, t.artist
        from tracks t
        join enrich_state e on e.tid = t.id
        left join track_tags tt on tt.tid = t.id
        where tt.tid is null
          and coalesce(e.mbid_at, 0) > 0
          and (coalesce(json_extract(t.meta, '$.mbid'), '') = '' or coalesce(e.meta_at, 0) > 0)
        limit 200"""
    ).fetchall()
    if not untagged:
        return

    artist_tags: dict[str, list[tuple[str, float]]] = {}
    for row in untagged:
        na = norm(clean_artist(row[1]) or row[1])
        if not na or na in artist_tags:
            continue
        found = db.execute(
            """select tt.tag, avg(tt.weight) as w, count(*) as c
            from track_tags tt
            join tracks t2 on t2.id = tt.tid
            where substr(t2.key, 1, instr(t2.key, char(10)) - 1) = ?
              and tt.source != 'artist_inferred'
            group by tt.tag
            order by c desc, w desc
            limit 4""",
            (norm(row[1]),),
        ).fetchall()
        artist_tags[na] = [
            (str(r[0]), round(clamp(float(r[1]) * 0.65), 4)) for r in found if r[0]
        ]

    with db:
        for tid, artist in untagged:
            na = norm(clean_artist(artist) or artist)
            for tag, w in artist_tags.get(na, ()):
                if w >= 0.15:
                    db.execute(
                        "insert or ignore into track_tags(tid, tag, weight, source) values(?, ?, ?, 'artist_inferred')",
                        (int(tid), tag, w),
                    )
                    stats["tags"] += 1


def _pass_album_covers(
    db: sqlite3.Connection,
    root: Path,
    limit: int,
    *,
    ytm_ok: bool,
    lb_ok: bool,
    stats: dict,
) -> None:
    """Fetch 1 shared cover image per uncovered library album without downloading track audio."""
    if not ytm_ok and not lb_ok:
        return
    covered_tids: set[int] = set()
    cdir = root / "covers"
    if cdir.is_dir():
        for entry in os.scandir(cdir):
            if entry.is_file():
                stem, dot, ext = entry.name.partition(".")
                if dot and f".{ext}" in COVER_EXTS and stem.isdigit():
                    covered_tids.add(int(stem))

    tried_raw = db.execute("select value from settings where k='album_covers_tried'").fetchone()
    try:
        tried: dict[str, float] = json.loads(tried_raw[0]) if tried_raw else {}
        if not isinstance(tried, dict):
            tried = {}
    except ValueError:
        tried = {}
    now = time.time()

    albums = db.execute(
        """select artist, trim(coalesce(json_extract(meta, '$.album'), '')) as alb,
                  group_concat(id) as ids
           from tracks
           where coalesce(candidate, 0) = 0
             and not disliked and not reported
             and trim(coalesce(json_extract(meta, '$.album'), '')) != ''
           group by lower(artist), lower(alb)
           order by sum(liked) desc, count(*) desc
           limit 250"""
    ).fetchall()

    pending: list[tuple[str, str, str]] = []
    for artist, alb, raw_ids in albums:
        key = album_cover_key(artist, alb)
        if not key:
            continue
        if album_cover_path(root, artist, alb) is not None:
            continue
        if raw_ids and any(p.isdigit() and int(p) in covered_tids for p in raw_ids.split(",")):
            continue
        if now - float(tried.get(key, 0.0)) < 7 * 86400:
            continue
        pending.append((str(artist), str(alb), key))
        if len(pending) >= max(1, min(limit, 8)):
            break

    if not pending:
        return

    yt_client = None
    if ytm_ok:
        req_sess = requests.Session()
        req_sess.request = partial(req_sess.request, timeout=_REQUEST_TIMEOUT)
        yt_client = YTMusic(requests_session=req_sess)

    for idx, (artist, alb, key) in enumerate(pending):
        if idx > 0:
            _sleep(_REQUEST_DELAY)
        cover_url = ""
        if yt_client is not None:
            try:
                q = f"{clean_artist(artist) or artist} {alb}"
                hits = yt_client.search(q, filter="albums", limit=2) or yt_client.search(q, filter="songs", limit=2) or []
                for h in hits:
                    thumbs = (h or {}).get("thumbnails") or []
                    if thumbs and isinstance(thumbs[-1], dict) and thumbs[-1].get("url"):
                        cover_url = str(thumbs[-1]["url"])
                        break
            except (YTMusicError, requests.RequestException, OSError, ValueError, TypeError):
                cover_url = ""
        if not cover_url and lb_ok:
            try:
                q = f'artist:"{clean_artist(artist) or artist}" AND releasegroup:"{alb}"'
                mb = _http_get_json(
                    "https://musicbrainz.org/ws/2/release-group/",
                    {"query": q, "fmt": "json", "limit": 1},
                )
                rgs = (mb or {}).get("release-groups") if isinstance(mb, dict) else None
                if isinstance(rgs, list) and rgs and isinstance(rgs[0], dict) and rgs[0].get("id"):
                    rg_id = str(rgs[0]["id"]).strip()
                    cover_url = f"https://coverartarchive.org/release-group/{rg_id}/front-500"
            except (_RateLimited, _RequestFailed):
                cover_url = ""

        tried[key] = time.time()
        if cover_url and save_album_cover_url(root, artist, alb, cover_url) is not None:
            stats["album_covers"] = stats.get("album_covers", 0) + 1

    # Bound stored tried map
    if len(tried) > 4000:
        cutoff = sorted(tried.values(), reverse=True)[3000]
        tried = {k: v for k, v in tried.items() if v >= cutoff}
    if _has_table(db, "settings"):
        with db:
            db.execute(
                "insert or replace into settings values('album_covers_tried', ?)",
                (json.dumps(tried),),
            )


def enrich_once(
    db: sqlite3.Connection,
    *,
    limit: int = 20,
    permissions: dict | None = None,
    root: Path | None = None,
) -> dict:
    """Run one polite rate-limited enrichment batch across MBID, metadata/tags, links, and album covers."""
    if not _has_table(db, "enrich_state") or not _has_column(db, "tracks", "candidate"):
        ensure_schema(db)

    perms = _load_permissions(db) if permissions is None else dict(permissions)
    limit = max(1, int(limit))

    lb_ok = bool(perms.get("listenbrainz") or perms.get("enrichment"))
    ytm_ok = bool(perms.get("ytmusic") or perms.get("youtube"))
    lfm_env = (os.getenv("LASTFM_API_KEY") or "").strip()
    if "lastfm" in perms:
        lfm_key = lfm_env if perms.get("lastfm") else ""
    else:
        lfm_key = lfm_env if lb_ok else ""

    stats = {
        "mbid": 0,
        "meta": 0,
        "tags": 0,
        "links": 0,
        "artist_links": 0,
        "candidates": 0,
        "errors": 0,
        "worked": False,
    }
    if not lb_ok and not ytm_ok and not lfm_key:
        return stats

    if lb_ok:
        _pass_mbid(db, limit, stats)
        _pass_metadata(db, limit, stats)

    _pass_links(db, limit, lb_ok=lb_ok, ytm_ok=ytm_ok, lfm_key=lfm_key, stats=stats)
    _propagate_local_and_artist_tags(db, stats)
    if root is not None:
        _pass_album_covers(db, root, limit, ytm_ok=ytm_ok, lb_ok=lb_ok, stats=stats)

    stats["worked"] = any(
        stats.get(k, 0) > 0
        for k in ("mbid", "meta", "tags", "links", "artist_links", "candidates", "album_covers")
    )
    return stats


def _wait(stop_event: threading.Event | None, seconds: float) -> None:
    if stop_event is not None:
        stop_event.wait(seconds)
    else:
        time.sleep(seconds)


def process_enrichment(
    app_context,
    get_db,
    *,
    root: Path | None = None,
    stop_event: threading.Event | None = None,
    idle_sleep: float = 30.0,
    active_sleep: float = 4.0,
    batch_limit: int = 15,
) -> None:
    """Background daemon loop calling enrich_once with polite sleeps when permitted."""
    while stop_event is None or not stop_event.is_set():
        worked = False
        try:
            with app_context():
                con = get_db()
                if not _has_table(con, "enrich_state") or not _has_column(con, "tracks", "candidate"):
                    ensure_schema(con)
                perms = _load_permissions(con)
                if _enrichment_allowed(perms):
                    kwargs = {"limit": batch_limit, "permissions": perms}
                    if root is not None:
                        kwargs["root"] = root
                    result = enrich_once(con, **kwargs)
                    worked = bool(result.get("worked"))
        except Exception:
            log.exception("Could not run background enrichment")
            _wait(stop_event, max(10.0, idle_sleep))
            continue
        _wait(stop_event, active_sleep if worked else idle_sleep)
