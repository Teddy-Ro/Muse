import hmac
import json
import math
import os
import secrets
import sqlite3
import threading
import time
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from flask import (
    Flask,
    Response,
    abort,
    g,
    jsonify,
    request,
    send_file,
    session,
    stream_with_context,
)
from werkzeug.exceptions import HTTPException

from engine import DEFAULT, MODES, WEIGHTS, clamp, config, learn, norm, rank
from library import SCHEMA, jamendo, metadata, parse, related, upsert
from muse.audio import stage
from muse.cache import LibraryCache
from muse.covers import COVER_EXTS, cover_path, extract_embedded_cover
from muse.jobs import SCHEMA as JOB_SCHEMA
from muse.jobs import Jobs, process_jobs
from muse.providers import Catalogue, configured
from muse.routes import source_routes
from muse.stream import streams

try:
    from engine import update_bandit
except ImportError:

    def update_bandit(db, features, reward, *, now=None):
        return {}


try:
    from muse.enricher import (
        ENRICH_SCHEMA,
        enrich_once,
        enrich_status,
        ensure_schema,
        process_enrichment,
    )
except ImportError:
    ENRICH_SCHEMA = ""

    def ensure_schema(con):
        cols = {row[1] for row in con.execute("pragma table_info(tracks)")}
        if "candidate" not in cols:
            con.execute("alter table tracks add column candidate integer default 0")

    def enrich_status(con):
        total = con.execute("select count(*) from tracks").fetchone()[0]
        cands = con.execute("select count(*) from tracks where coalesce(candidate, 0)=1").fetchone()[0]
        return {
            "total": total,
            "library": total - cands,
            "candidates": cands,
            "with_mbid": 0,
            "with_tags": 0,
            "with_links": 0,
            "with_embeddings": 0,
            "pending_mbid": total - cands,
            "pending_meta": 0,
            "pending_links": 0,
        }

    def enrich_once(con, *, limit=20, permissions=None):
        return {"processed": 0}

    def process_enrichment(app_context, get_db):
        return None


try:
    from muse.recsys_v2 import (
        BANDIT_SIGNALS,
        build_vibes,
        get_clap_presets,
        get_map_points,
        get_vibes,
        get_wave_map,
        ingest_feature_record,
        rebalance_queue,
        rename_vibe,
        session_vibe_summary,
    )
except ImportError:
    try:
        from muse.recsys_v2 import (
            BANDIT_SIGNALS,
            build_vibes,
            get_clap_presets,
            get_map_points,
            get_vibes,
            ingest_feature_record,
            rebalance_queue,
            rename_vibe,
            session_vibe_summary,
        )
    except ImportError:
        BANDIT_SIGNALS = tuple(WEIGHTS) + ("graph", "cluster")

        def build_vibes(con, *, force=False):
            return []

        def get_vibes(con):
            return []

        def rename_vibe(con, cluster_id, name):
            return None

        def get_map_points(con):
            return {"points": [], "clusters": []}

        def session_vibe_summary(con, context):
            return {"active": False, "strength": 0.0, "boost": [], "avoid": [], "label": ""}

        def rebalance_queue(
            con, c, playable, excluded, tail, context, current_queue, learned, *, offset=0, now=None, **kwargs
        ):
            locked = [int(i) for i in current_queue[: max(0, int(offset))]]
            rows, stats = rank(con, c, playable, set(excluded) | set(locked), tail, context, 30, learned, now=now)
            vibe = session_vibe_summary(con, context)
            return rows, stats, vibe

        def ingest_feature_record(con, data):
            if data.get("type") == "clap_presets":
                con.execute(
                    "insert or replace into settings values(?,?)",
                    ("clap_presets", json.dumps({"model": data.get("model", "clap"), "presets": data.get("presets", [])})),
                )
                return None, "clap_presets"
            tid = upsert(con, data, "features")
            return tid, "track"

        def get_clap_presets(con):
            return []

    def get_wave_map(
        con,
        c,
        playable,
        excluded,
        tail,
        context,
        learned,
        *,
        current_id=None,
        pinned=None,
        artist_limit=2,
        limit=34,
        now=None,
    ):
        pinned_list = list(pinned or [])
        pinned_ids = {int(p["id"]) for p in pinned_list if "id" in p}
        rows, stats = rank(
            con, c, playable, set(excluded) | pinned_ids, tail, context, max(limit, 34), learned, now=now
        )
        nodes = [
            {
                "id": int(p["id"]),
                "x": max(80.0, min(1320.0, float(p["x"]))),
                "y": max(70.0, min(610.0, float(p["y"]))),
                "pinned": True,
                "cluster_id": None,
                "region": "",
                "why": {},
            }
            for p in pinned_list
            if "id" in p
        ]
        cols = 7
        idx = 0
        for r in rows:
            if len(nodes) >= limit:
                break
            x = 140.0 + (idx % cols) * 180.0
            y = 110.0 + (idx // cols) * 125.0
            idx += 1
            nodes.append(
                {
                    "id": int(r["id"]),
                    "x": max(80.0, min(1320.0, x)),
                    "y": max(70.0, min(610.0, y)),
                    "pinned": False,
                    "cluster_id": None,
                    "region": "",
                    "why": r,
                }
            )
        return {
            "nodes": nodes,
            "regions": [],
            "mode": c["mode"],
            "vibe": session_vibe_summary(con, context),
            "stats": stats,
        }


try:
    from muse.gdrive import (
        GDriveStorage,
        export_pending_manifest,
        gdrive_status,
        prefetch_batch,
        process_gdrive,
        sync_features_from_gdrive,
    )
except ImportError:

    class GDriveStorage:
        def __init__(self, remote=None, rclone_bin="rclone", config_path=None):
            self.remote = remote or ""

        @classmethod
        def from_env(cls):
            return cls(os.getenv("GDRIVE_REMOTE", ""))

        def is_configured(self):
            return False

    def gdrive_status(con, storage=None):
        archived = con.execute("select count(*) from tracks where path like 'gdrive/%'").fetchone()[0]
        cached = con.execute("select count(*) from tracks where path like 'cache/%'").fetchone()[0]
        return {
            "configured": False,
            "remote": (storage.remote if storage else ""),
            "rclone_available": False,
            "archived_tracks": archived,
            "local_cache_tracks": cached,
            "pending_audio_features": 0,
            "daily_prefetched": 0,
            "daily_limit": int(os.getenv("PREFETCH_DAILY_LIMIT", "500")),
            "target_pool": int(os.getenv("PREFETCH_TARGET_POOL", "5000")),
            "last_sync": 0,
        }

    def export_pending_manifest(con, root, storage=None):
        return {"pending": 0, "uploaded": False, "path": str(root / "pending_audio.json")}

    def sync_features_from_gdrive(con, root, storage):
        return {"imported": 0, "presets": False, "skipped": True}

    def prefetch_batch(con, root, jobs_factory, storage=None, *, limit=20):
        return {
            "attempted": 0,
            "downloaded": 0,
            "archived": 0,
            "daily_used": 0,
            "daily_limit": int(os.getenv("PREFETCH_DAILY_LIMIT", "500")),
            "remaining_pool": 0,
        }

    def process_gdrive(app_context, get_db, root, jobs_factory):
        return None


SIGNAL_KEYS = frozenset(WEIGHTS) | frozenset(BANDIT_SIGNALS)

ROOT = Path(__file__).resolve().parent
DATA = Path(os.getenv("WAVE_DATA", ROOT / "data")).resolve()
CLOUD = os.getenv("WAVE_LIBRARY")
PASSWORD = os.getenv("WAVE_PASSWORD")
CLIENT = os.getenv("JAMENDO_CLIENT_ID")
LIMIT = int(os.getenv("WAVE_CACHE_MB", "5120")) * 1024**2
catalogue = Catalogue(configured(CLIENT))
DEFAULT_PREFETCH = 5
MAX_PREFETCH = 30
app = Flask(__name__)
app.config.update(
    SECRET_KEY=secrets.token_hex(32),
    MAX_CONTENT_LENGTH=150 * 1024**2,
    SESSION_COOKIE_SAMESITE="Strict",
    SESSION_COOKIE_SECURE=bool(os.getenv("WAVE_HTTPS")),
)
rank_lock = threading.Lock()


def initialize():
    for folder in (DATA, DATA / "files", DATA / "cache", DATA / "covers"):
        folder.mkdir(exist_ok=True, parents=True)
    with closing(sqlite3.connect(DATA / "wave.db")) as con:
        con.executescript(SCHEMA + JOB_SCHEMA)
        with con:
            ensure_schema(con)


def db():
    if "db" not in g:
        g.db = sqlite3.connect(DATA / "wave.db", timeout=15)
        g.db.row_factory = sqlite3.Row
        g.db.execute("pragma foreign_keys=on")
    return g.db


@app.teardown_appcontext
def close(_):
    if "db" in g:
        g.db.close()


def get(k, default):
    row = db().execute("select value from settings where k=?", (k,)).fetchone()
    return json.loads(row[0]) if row else default


def put(k, v):
    db().execute("insert or replace into settings values(?,?)", (k, json.dumps(v)))


def track(i):
    t = db().execute("select * from tracks where id=?", (i,)).fetchone()
    if not t:
        abort(404)
    return t


def public(t):
    m = json.loads(t["meta"])
    for k in ("vector", "cf"):
        m.pop(k, None)
    path = t["path"] or ""
    if streams.is_streaming(t["id"]):
        storage = "streaming"
    elif path.startswith("files/"):
        storage = "file"
    elif path.startswith("cache/") and (DATA / path).is_file():
        storage = "cache"
    elif path.startswith("cloud/"):
        storage = "cloud"
    elif path.startswith("gdrive/"):
        storage = "gdrive"
    elif t["stream"] and allowed_stream():
        storage = "stream"
    else:
        storage = "none"
    return dict(
        {
            k: t[k]
            for k in (
                "id",
                "artist",
                "title",
                "liked",
                "disliked",
                "known",
                "reported",
                "origin",
                "plays",
                "last",
            )
        },
        meta=m,
        storage=storage,
        playable=storage != "none",
        cloud=path.startswith("cloud/"),
        candidate=bool(t["candidate"]) if "candidate" in t.keys() else False,
        cover=f"/api/cover/{t['id']}" if cover_path(DATA, t["id"]) else None,
    )


def jobs():
    return Jobs(db(), DATA, catalogue, cache=library_cache())


def json_body():
    d = request.get_json()
    if not isinstance(d, dict):
        raise ValueError("Нужен JSON")
    return d


app.register_blueprint(source_routes(jobs, public, json_body))


@app.before_request
def gate():
    host = request.host.partition(":")[0]
    if not PASSWORD and (
        host not in ("localhost", "127.0.0.1") or request.remote_addr not in ("127.0.0.1", "::1")
    ):
        abort(403)
    if request.method == "POST" and (
        request.headers.get("X-Wave") != "1"
        or (request.origin and urlsplit(request.origin).netloc != request.host)
    ):
        abort(403)
    if (
        PASSWORD
        and request.path.startswith("/api/")
        and request.path != "/api/login"
        and not session.get("ok")
    ):
        abort(401)


@app.after_request
def protect(r):
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Referrer-Policy"] = "no-referrer"
    r.headers["Content-Security-Policy"] = (
        "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; "
        "style-src 'self' 'unsafe-inline'; media-src 'self' https://*.jamendo.com https://*.jamendo.net; "
        "img-src 'self' data: https://*.sndcdn.com https://*.googleusercontent.com https://*.ggpht.com; "
        "frame-src https://www.youtube-nocookie.com"
    )
    if request.path.startswith("/api/cover/"):
        r.headers["Cache-Control"] = "public, max-age=604800"
    elif request.path.startswith("/api/"):
        r.headers["Cache-Control"] = "private, no-store"
    return r


@app.errorhandler(HTTPException)
def http_error(e):
    return jsonify(
        error={
            401: "Нужен пароль",
            403: "Доступ закрыт",
            404: "Не найдено",
            413: "Слишком большой файл",
        }.get(e.code, "Ошибка запроса")
    ), e.code


@app.errorhandler(ValueError)
def invalid(e):
    return jsonify(error=str(e)[:180]), 400


@app.errorhandler(TypeError)
@app.errorhandler(KeyError)
@app.errorhandler(sqlite3.IntegrityError)
def bad_input(e):
    return jsonify(error="Проверь данные и названия"), 400


@app.get("/")
def index():
    return app.send_static_file("index.html")


@app.post("/api/login")
def login():
    if PASSWORD and not hmac.compare_digest(
        str(json_body().get("password", "")).encode(), PASSWORD.encode()
    ):
        time.sleep(0.6)
        abort(401)
    session.clear()
    session["ok"] = True
    return jsonify(ok=True)


@app.post("/api/logout")
def logout():
    session.clear()
    return jsonify(ok=True)


def allowed_stream():
    if "stream_allowed" not in g:
        g.stream_allowed = get("permissions", {}).get("jamendo", False)
    return g.stream_allowed


def _touch_list(pid):
    activity = get("list_activity", {})
    activity[str(pid)] = time.time()
    put("list_activity", activity)


def _ordered_lists(con):
    activity = get("list_activity", {})
    rows = con.execute(
        """select l.id, l.name, count(i.tid) as n, coalesce(max(t.last), 0) as last_played
           from lists l
           left join items i on l.id = i.pid
           left join tracks t on t.id = i.tid
           group by l.id"""
    ).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        item["activity"] = max(float(item.pop("last_played") or 0), float(activity.get(str(row["id"]), 0)))
        result.append(item)
    result.sort(key=lambda x: (x["activity"], x["id"]), reverse=True)
    return result


def _vibes_summary(con):
    has_clusters = con.execute(
        "select 1 from sqlite_master where type='table' and name='clusters'"
    ).fetchone()
    if not has_clusters:
        return []
    has_emb = con.execute(
        "select 1 from sqlite_master where type='table' and name='embeddings'"
    ).fetchone()
    if has_emb:
        rows = con.execute(
            """select c.id, c.name, c.user_named, c.tags,
                      (select count(*) from embeddings e
                       join tracks t on t.id = e.tid
                       where e.cluster_id = c.id and coalesce(t.candidate, 0) = 0) as count
               from clusters c
               order by count desc, c.id asc"""
        ).fetchall()
    else:
        rows = con.execute(
            "select id, name, user_named, tags, 0 as count from clusters order by id asc"
        ).fetchall()
    out = []
    for r in rows:
        try:
            tags = json.loads(r["tags"] or "[]")
        except ValueError:
            tags = []
        out.append(
            {
                "id": r["id"],
                "name": r["name"],
                "user_named": bool(r["user_named"]),
                "count": int(r["count"] or 0),
                "tags": tags[:5] if isinstance(tags, list) else [],
            }
        )
    return out


@app.get("/api/state")
def state():
    con = db()
    stats = con.execute(
        """select count(*) total, count(case when path!='' or (stream!='' and ?) then 1 end) playable,
        coalesce(sum(liked),0) likes, coalesce(sum(plays),0) plays
        from tracks where coalesce(candidate, 0)=0""",
        (allowed_stream(),),
    ).fetchone()
    return jsonify(
        stats=dict(stats),
        resume=get("resume", None),
        cfg=config(get("cfg", DEFAULT)),
        defaults=DEFAULT,
        modes=MODES,
        learned=get("weights", WEIGHTS),
        permissions=get("permissions", {}),
        password=bool(PASSWORD),
        lists=_ordered_lists(con),
        presets={k: json.loads(v) for k, v in con.execute("select * from presets")},
        rules=dict(con.execute("select * from artists")),
        sources=list(catalogue.providers),
        pending=jobs().summary().get("pending", 0),
        canDownload=jobs().can_download(),
        cloud=bool(CLOUD),
        jamendo=bool(CLIENT),
        cache=LIMIT // 1024**2,
        prefetch=get("prefetch", DEFAULT_PREFETCH),
        maxPrefetch=MAX_PREFETCH,
        vibes=_vibes_summary(con),
        enrich=enrich_status(con),
        gdrive=gdrive_status(con, GDriveStorage.from_env()),
        clapPresets=get_clap_presets(con),
        localVibeUrl=bool(os.getenv("LOCAL_VIBE_URL")),
    )


@app.post("/api/settings")
def settings():
    d = json_body()
    with db():
        if "prefetch" in d:
            n = d["prefetch"]
            if type(n) is not int or not 0 <= n <= MAX_PREFETCH:
                raise ValueError(f"Укажи целое число треков от 0 до {MAX_PREFETCH}")
            put("prefetch", n)
        if "cfg" in d:
            put("cfg", config(d["cfg"]))
        if "permissions" in d:
            put(
                "permissions",
                {
                    k: bool(d["permissions"].get(k))
                    for k in ("listenbrainz", "jamendo", "automatic", "enrichment", "prefetch_pool", *catalogue.providers)
                },
            )
        if "preset" in d:
            name = str(d["preset"]).strip()[:60]
            if not name:
                raise ValueError("Введи название")
            if d.get("remove"):
                db().execute("delete from presets where name=?", (name,))
            else:
                db().execute(
                    "insert or replace into presets values(?,?)", (name, json.dumps(config(d["cfg"])))
                )
    return state()


@app.get("/api/resume")
def resume():
    saved = get("resume", None)
    if not saved:
        return jsonify(rows=[])
    blocked = {k for k, v in db().execute("select * from artists") if v == "block"}
    saved_features = saved.get("features") if isinstance(saved.get("features"), dict) else {}
    rows = []
    for i in [saved["id"], *saved["queue"]]:
        t = db().execute("select * from tracks where id=?", (i,)).fetchone()
        if not t or t["disliked"] or t["reported"] or norm(t["artist"]) in blocked:
            continue
        item = public(t)
        if item["playable"]:
            feats = saved_features.get(str(i))
            if isinstance(feats, dict) and feats:
                item["why"] = {"features": feats}
            rows.append(item)
    return jsonify(
        rows=rows,
        position=saved["position"] if rows and rows[0]["id"] == saved["id"] else 0,
        ranges=saved.get("ranges", []) if rows and rows[0]["id"] == saved["id"] else [],
        wave=saved["wave"],
    )


@app.get("/api/track/<int:i>")
def single(i):
    return jsonify(public(track(i)))


def _available_cover_ids():
    folder = DATA / "covers"
    if not folder.is_dir():
        return set()
    ids = set()
    for entry in os.scandir(folder):
        if entry.is_file():
            stem, dot, ext = entry.name.partition(".")
            if dot and f".{ext}" in COVER_EXTS and stem.isdigit():
                ids.add(int(stem))
    return ids


def _first_cover(raw_ids, cover_ids):
    if not raw_ids or not cover_ids:
        return None
    for part in raw_ids.split(","):
        if part.isdigit() and int(part) in cover_ids:
            return f"/api/cover/{part}"
    return None


@app.get("/api/artists")
def artists():
    a = request.args
    con = db()
    q = norm(a.get("q", ""))
    cond = ["trim(artist) != ''", "coalesce(candidate, 0) = 0"]
    params = []
    if q:
        cond.append("instr(substr(key, 1, instr(key, char(10)) - 1), ?) > 0")
        params.append(q)
    if a.get("liked") in ("1", "true"):
        cond.append("liked=1")
    offset = max(0, int(a.get("offset", 0)))
    limit = max(1, min(100, int(a.get("limit", 50))))
    rows = con.execute(
        f"""select artist as name, count(*) as count, group_concat(id) as ids
            from tracks where {' and '.join(cond)}
            group by artist
            order by count desc, lower(artist) asc
            limit ? offset ?""",
        [*params, limit + 1, offset],
    ).fetchall()
    cover_ids = _available_cover_ids()
    return jsonify(
        rows=[
            {
                "name": r["name"],
                "count": r["count"],
                "cover": _first_cover(r["ids"], cover_ids),
            }
            for r in rows[:limit]
        ],
        more=len(rows) > limit,
    )


@app.get("/api/albums")
def albums():
    a = request.args
    con = db()
    q = norm(a.get("q", ""))
    album_expr = "trim(coalesce(json_extract(meta, '$.album'), ''))"
    cond = [f"{album_expr} != ''", "coalesce(candidate, 0) = 0"]
    params = []
    if q:
        con.create_function("w_norm", 1, lambda s: norm(s or ""))
        cond.append(
            f"(instr(w_norm({album_expr}), ?) > 0 or instr(substr(key, 1, instr(key, char(10)) - 1), ?) > 0)"
        )
        params.extend((q, q))
    if a.get("liked") in ("1", "true"):
        cond.append("liked=1")
    offset = max(0, int(a.get("offset", 0)))
    limit = max(1, min(100, int(a.get("limit", 50))))
    rows = con.execute(
        f"""select {album_expr} as name, artist,
                   max(nullif(json_extract(meta, '$.year'), '')) as year,
                   count(*) as count,
                   group_concat(id) as ids
            from tracks where {' and '.join(cond)}
            group by {album_expr}, artist
            order by count desc, lower(name) asc, lower(artist) asc
            limit ? offset ?""",
        [*params, limit + 1, offset],
    ).fetchall()
    cover_ids = _available_cover_ids()
    return jsonify(
        rows=[
            {
                "name": r["name"],
                "artist": r["artist"],
                "year": r["year"] if r["year"] is not None else "",
                "count": r["count"],
                "cover": _first_cover(r["ids"], cover_ids),
            }
            for r in rows[:limit]
        ],
        more=len(rows) > limit,
    )


@app.get("/api/tracks")
def tracks():
    a = request.args
    cond = ["instr(key,?)>0"]
    params = [norm(a.get("q", ""))]
    sort = "id desc"
    if a.get("list"):
        cond.append("id in (select tid from items where pid=?)")
        params.append(int(a["list"]))
    if a.get("artist"):
        cond.append("artist=?")
        params.append(a["artist"])
    if a.get("album"):
        cond.append("trim(coalesce(json_extract(meta,'$.album'),''))=?")
        params.append(a["album"].strip())
    kind = a.get("kind")
    if kind == "candidates":
        cond.append("coalesce(candidate, 0)=1")
    else:
        cond.append("coalesce(candidate, 0)=0")
    if kind in ("liked", "recent", "audio", "missing", "rejected", "reports"):
        cond.append(
            dict(
                liked="liked",
                recent="last>0",
                audio="(path!='' or stream!='')",
                missing="(path='' and stream='')",
                rejected="disliked",
                reports="reported",
            )[kind]
        )
    if kind in ("audio", "missing") and not allowed_stream():
        cond[-1] = "path!=''" if kind == "audio" else "path=''"
    if kind == "recent":
        sort = "last desc"
    offset = max(0, int(a.get("offset", 0)))
    limit = max(1, min(100, int(a.get("limit", 50))))
    rows = (
        db()
        .execute(
            f"select * from tracks where {' and '.join(cond)} order by {sort} limit ? offset ?",
            [*params, limit + 1, offset],
        )
        .fetchall()
    )
    return jsonify(rows=[public(t) for t in rows[:limit]], more=len(rows) > limit)


def playlist(name):
    name = name.strip()[:100]
    if not name:
        raise ValueError("Введи название плейлиста")
    db().execute("insert or ignore into lists(name) values(?)", (name,))
    return db().execute("select id from lists where name=?", (name,)).fetchone()[0]


@app.post("/api/list")
def edit_list():
    d = json_body()
    with db():
        pid = d.get("pid") or playlist(d.get("name", ""))
        if d.get("delete"):
            db().execute("delete from lists where id=?", (pid,))
            activity = get("list_activity", {})
            if str(pid) in activity:
                activity.pop(str(pid), None)
                put("list_activity", activity)
        else:
            if d.get("id"):
                sql = (
                    "delete from items where pid=? and tid=?"
                    if d.get("remove")
                    else "insert or ignore into items values(?,?)"
                )
                db().execute(sql, (pid, d["id"]))
                if not d.get("remove"):
                    db().execute("update tracks set candidate=0 where id=?", (d["id"],))
            _touch_list(pid)
    return jsonify(pid=pid)


@app.post("/api/import")
def ingest():
    d = json_body()
    demo = d.get("demo")
    rows = json.loads((ROOT / "samples/muse.json").read_text()) if demo else parse(d["text"])
    ids = set()
    with db():
        pid = playlist(d["name"]) if d.get("name", "").strip() and not demo else None
        for data in rows:
            i = upsert(db(), data, "demo" if demo else "import")
            if not i:
                continue
            ids.add(i)
            if pid:
                db().execute("insert or ignore into items values(?,?)", (pid, i))
            if demo:
                if "score" not in data:
                    start = i
                else:
                    db().execute(
                        "insert or replace into links values(?,?,?)", (start, i, data["score"] / 36)
                    )
        if not ids:
            raise ValueError("Не найдено строк вида «Исполнитель — Трек»")
        if demo:
            db().execute("update tracks set known=1 where id=?", (start,))
        else:
            if pid:
                _touch_list(pid)
            jobs().enqueue(ids, automatic=True)
    return jsonify(count=len(ids), seed=start if demo else None, pid=pid)


@app.post("/api/features")
def import_features():
    """An enrichment file is not a playlist and must not change familiarity or preferences."""
    stream = request.files["file"].stream
    count = 0
    presets = False
    with db():
        lines = iter(lambda: stream.readline(256 * 1024 + 1), b"")
        for n, line in enumerate(lines, 1):
            if len(line) > 256 * 1024:
                raise ValueError(f"Строка {n} длиннее 256 КиБ. Изменения отменены.")
            if not line.strip():
                continue
            try:
                data = json.loads(line)
                if not isinstance(data, dict):
                    raise ValueError()
                tid, kind = ingest_feature_record(db(), data)
                if kind == "clap_presets":
                    presets = True
                elif not tid:
                    raise ValueError()
            except (ValueError, TypeError, AttributeError, OverflowError) as err:
                raise ValueError(f"Проверь строку {n} файла признаков. Изменения отменены.") from err
            count += 1
        if not count:
            raise ValueError("Файл признаков пуст")
    return jsonify(count=count, presets=presets)


@app.get("/api/cover/<int:i>")
def cover(i):
    path = cover_path(DATA, i)
    if not path:
        abort(404)
    return send_file(path, conditional=True)


@app.post("/api/prepare/<int:i>")
def prepare_track(i):
    track(i)
    data = request.get_json(silent=True) or {}
    raw_protect = data.get("protect") if isinstance(data, dict) else None
    protect = []
    if isinstance(raw_protect, list):
        protect = [int(x) for x in raw_protect[:30] if isinstance(x, int) and not isinstance(x, bool)]
    ok, is_streaming = jobs().ensure_stream(
        i, protect=protect, cache=library_cache(), wait_complete=False
    )
    return jsonify(ready=ok, streaming=is_streaming, track=public(track(i)))


@app.post("/api/upload")
def upload():
    f = request.files["file"]
    with stage(DATA, f.filename or "", iter(lambda: f.stream.read(65536), b"")) as file, db():
        info = file.info
        if request.form.get("id"):
            t = track(int(request.form["id"]))
            info.update(artist=t["artist"], title=t["title"])
        i = upsert(db(), info, "file", file.relative)
        file.publish(DATA)
    extract_embedded_cover(DATA, i, DATA / file.relative)
    return jsonify(public(track(i)))


def library_cache():
    storage = GDriveStorage.from_env()
    try:
        return LibraryCache(db(), DATA, CLOUD, LIMIT, gdrive=storage)
    except TypeError:
        return LibraryCache(db(), DATA, CLOUD, LIMIT)


@app.post("/api/prefetch")
def prefetch():
    d = json_body()
    queue = d["queue"]
    if not isinstance(queue, list) or not 1 <= len(queue) <= get("prefetch", DEFAULT_PREFETCH):
        return jsonify(cached=False)
    # One request per file. Earlier queue entries take priority in a small cache.
    t = track(int(queue[-1]))
    protect = [d["current"], *queue[:-1]]
    if (CLOUD and t["path"].startswith("cloud/")) or t["path"].startswith("gdrive/"):
        try:
            file = library_cache().resolve(t, protect=protect)
        except OSError:
            return jsonify(cached=False)
        return jsonify(cached=file.parent == DATA / "cache")
    if (not t["path"] or (t["path"].startswith("cache/") and not (DATA / t["path"]).is_file())) and not (
        t["stream"] and allowed_stream()
    ):
        if jobs().can_download():
            return jsonify(cached=jobs().ensure(t["id"], protect=protect, cache=library_cache()))
    return jsonify(cached=False)


@app.get("/api/play/<int:i>")
def play(i):
    t = track(i)
    if t["path"]:
        try:
            file = library_cache().resolve(t)
        except PermissionError:
            abort(403)
        except FileNotFoundError:
            file = None
            if not streams.is_streaming(i) and t["path"].startswith("cache/"):
                with db():
                    db().execute("update tracks set path='' where id=? and path=?", (i, t["path"]))
        if file is not None and file.is_file():
            return send_file(file, conditional=True)
    active = streams.get(i)
    if active is not None:
        return Response(
            stream_with_context(active.iter_bytes()),
            mimetype=active.mime,
            headers={"Accept-Ranges": "none", "Cache-Control": "no-store"},
        )
    if t["stream"] and get("permissions", {}).get("jamendo"):
        return app.redirect(t["stream"])
    abort(404)


@app.post("/api/scan")
def scan():
    return jsonify(count=library_cache().scan())


@app.post("/api/seeds")
def suggest_seeds():
    """Preview the exact outgoing titles before any external request."""
    cfg = config(json_body()["cfg"])
    con = db()
    source = cfg["source"]
    where = "(t.liked or t.last>0 or t.origin in ('file','cloud','import','subsonic','openverse') or exists(select 1 from items where tid=t.id))"
    args = []
    if source == "track":
        where = "t.id=?"
        args = [cfg["seed"]]
    if source == "list":
        where = "exists(select 1 from items where pid=? and tid=t.id)"
        args = [cfg["seed"]]
    if source == "artist":
        where = "t.artist=?"
        args = [cfg["seed"]]
    if source == "album":
        album_expr = "trim(coalesce(json_extract(t.meta,'$.album'),''))"
        if "\n" in cfg["seed"]:
            alb_artist, alb_name = cfg["seed"].split("\n", 1)
            where = f"t.artist=? and {album_expr}=?"
            args = [alb_artist.strip(), alb_name.strip()]
        else:
            where = f"{album_expr}=?"
            args = [cfg["seed"].strip()]
    if source == "recent":
        where = "t.last>0"
    if source == "liked":
        where = "t.liked=1"
    if source == "vibe" and str(cfg["seed"]).isdecimal():
        has_emb = con.execute(
            "select 1 from sqlite_master where type='table' and name='embeddings'"
        ).fetchone()
        if has_emb:
            where = "exists(select 1 from embeddings e where e.tid=t.id and e.cluster_id=?)"
            args = [int(cfg["seed"])]
    if source == "preset":
        where = "coalesce(t.candidate, 0)=0"
        args = []
    order = "last desc" if source == "recent" else "liked desc, last desc, random()"
    rows = con.execute(
        f"select id,artist,title from tracks t where {where} and not disliked and not reported order by {order} limit 40",
        args,
    )
    rules = dict(con.execute("select artist,rule from artists"))
    seeds = []
    for row in rows:
        if rules.get(norm(row["artist"])) == "block":
            continue
        if source not in ("artist", "album") and any(s["artist"] == row["artist"] for s in seeds):
            continue
        seeds.append(dict(row))
        if len(seeds) == 3:
            break
    return jsonify(seeds=seeds)


@app.post("/api/discover")
def discover():
    d = json_body()
    provider = d["provider"]
    if not get("permissions", {}).get(provider):
        raise ValueError("Разреши этот источник в настройках")
    try:
        if provider == "listenbrainz":
            t = track(int(d["id"]))
            pairs = related(t["artist"], t["title"])
            with db():
                ids = []
                for data, strength in pairs:
                    i = upsert(db(), data, "listenbrainz")
                    ids.append(i)
                    db().execute("insert or replace into links values(?,?,?)", (t["id"], i, strength))
                jobs().enqueue(ids, automatic=True)
            return jsonify(count=len(pairs))
        if provider == "jamendo" and CLIENT:
            results = list(jamendo(CLIENT, str(d["query"])[:150]))
            with db():
                for data, url in results:
                    upsert(db(), data, "jamendo", stream=url)
            return jsonify(count=len(results))
    except (OSError, json.JSONDecodeError) as e:
        raise ValueError("Источник не отвечает. Попробуй позже.") from e
    raise ValueError("Источник не подключён")


def _wave_exclude(con, audio, on_demand, raw_exclude):
    exclude = {int(i) for i in raw_exclude[:2000]}
    if audio and not on_demand and not get("permissions", {}).get("jamendo"):
        exclude.update(x[0] for x in con.execute("select id from tracks where path='' and stream!=''"))
    if audio and on_demand:
        now = time.time()
        exclude.update(
            x[0]
            for x in con.execute(
                """select tid from source_jobs
                   where (state='missing' and updated>?) or (state='error' and updated>?)""",
                (now - 86400, now - 3600),
            )
        )
    return exclude


def _parse_preset_vector(raw):
    if raw is None:
        return None
    if not isinstance(raw, list) or not (1 <= len(raw) <= 2048):
        raise ValueError("Проверь вектор настроения")
    vec = [float(x) for x in raw]
    if not all(math.isfinite(x) for x in vec):
        raise ValueError("Проверь вектор настроения")
    return vec


@app.post("/api/wave")
def wave():
    d = json_body()
    c = config(d["cfg"])
    con = db()
    audio = d.get("audio", True)
    on_demand = bool(d.get("onDemand")) and jobs().can_download()
    exclude = _wave_exclude(con, audio, on_demand, d.get("exclude", []))
    ctx = [(int(i), float(v)) for i, v in d.get("context", [])[-10:]]
    preset_vec = _parse_preset_vector(d.get("presetVector"))
    with rank_lock, con:
        # The compact catalogue scan and streamed candidate scan need a consistent snapshot.
        con.execute("begin")
        rank_kwargs = {"preset_vector": preset_vec} if preset_vec is not None else {}
        try:
            rows, stats = rank(
                con,
                c,
                audio and not on_demand,
                exclude,
                d.get("tail", [])[-100:],
                ctx,
                30,
                get("weights", WEIGHTS),
                **rank_kwargs,
            )
        except TypeError:
            rows, stats = rank(
                con,
                c,
                audio and not on_demand,
                exclude,
                d.get("tail", [])[-100:],
                ctx,
                30,
                get("weights", WEIGHTS),
            )
        vibe = session_vibe_summary(con, ctx)
    return jsonify(rows=[dict(public(track(row["id"])), why=row) for row in rows], stats=stats, vibe=vibe)


@app.post("/api/wave/rebalance")
def wave_rebalance():
    d = json_body()
    c = config(d.get("cfg", get("cfg", DEFAULT)))
    con = db()
    audio = d.get("audio", True)
    on_demand = bool(d.get("onDemand")) and jobs().can_download()
    exclude = _wave_exclude(con, audio, on_demand, d.get("exclude", []))
    tail = d.get("tail", [])[-100:]
    ctx = [(int(i), float(v)) for i, v in d.get("context", [])[-10:]]
    current_queue = [int(x) for x in d.get("queue", [])[:100]]
    offset = max(0, min(10, int(d.get("offset", c.get("rebalanceOffset", 0)))))
    preset_vec = _parse_preset_vector(d.get("presetVector"))
    with rank_lock, con:
        con.execute("begin")
        reb_kwargs = {"offset": offset}
        if preset_vec is not None:
            reb_kwargs["preset_vector"] = preset_vec
        try:
            rows, stats, vibe = rebalance_queue(
                con,
                c,
                audio and not on_demand,
                exclude,
                tail,
                ctx,
                current_queue,
                get("weights", WEIGHTS),
                **reb_kwargs,
            )
        except TypeError:
            rows, stats, vibe = rebalance_queue(
                con,
                c,
                audio and not on_demand,
                exclude,
                tail,
                ctx,
                current_queue,
                get("weights", WEIGHTS),
                offset=offset,
            )
    return jsonify(
        rows=[dict(public(track(row["id"])), why=row) for row in rows],
        stats=stats,
        vibe=vibe,
    )


@app.get("/api/vibes")
def vibes_list():
    con = db()
    with con:
        vibes = get_vibes(con)
    return jsonify(vibes=vibes)


@app.post("/api/vibes/rebuild")
def vibes_rebuild():
    con = db()
    with con:
        vibes = build_vibes(con, force=True)
    return jsonify(vibes=vibes)


@app.post("/api/vibes/<int:cid>")
def vibe_rename(cid):
    d = json_body()
    name = str(d.get("name") or "").strip()[:80]
    if not name:
        raise ValueError("Введи название вайба")
    con = db()
    with con:
        vibe = rename_vibe(con, cid, name)
    if not vibe:
        abort(404)
    return jsonify(vibe=vibe, vibes=get_vibes(con))


@app.get("/api/map")
def song_map():
    con = db()
    data = get_map_points(con)
    if not data.get("points"):
        has_tracks = con.execute("select 1 from tracks where coalesce(candidate, 0)=0 limit 1").fetchone()
        if has_tracks:
            with con:
                build_vibes(con, force=False)
            data = get_map_points(con)
    return jsonify(data)


@app.post("/api/map/wave")
def map_wave():
    d = json_body()
    c = config(d.get("cfg", get("cfg", DEFAULT)))
    con = db()
    audio = bool(d.get("audio", True))
    on_demand = bool(d.get("onDemand")) and jobs().can_download()
    exclude = _wave_exclude(con, audio, on_demand, d.get("exclude", []))
    tail = d.get("tail", [])[-100:]
    ctx = [(int(i), float(v)) for i, v in d.get("context", [])[-10:]]
    raw_cur = d.get("currentId")
    current_id = int(raw_cur) if raw_cur is not None and not isinstance(raw_cur, bool) else None
    raw_pinned = d.get("pinned") or []
    if not isinstance(raw_pinned, list):
        raise ValueError("Проверь список закреплённых треков")
    pinned = []
    for item in raw_pinned[:60]:
        if not isinstance(item, dict) or "id" not in item:
            continue
        x = float(item.get("x", 700.0))
        y = float(item.get("y", 340.0))
        if not (math.isfinite(x) and math.isfinite(y)):
            continue
        pinned.append({"id": int(item["id"]), "x": x, "y": y})
    artist_limit = max(0, min(20, int(d.get("artistLimit", 2))))
    limit = max(6, min(60, int(d.get("limit", 34))))
    preset_vec = _parse_preset_vector(d.get("presetVector"))
    with rank_lock, con:
        con.execute("begin")
        map_kwargs = dict(
            current_id=current_id,
            pinned=pinned,
            artist_limit=artist_limit,
            limit=limit,
        )
        if preset_vec is not None:
            map_kwargs["preset_vector"] = preset_vec
        raw = get_wave_map(
            con,
            c,
            audio and not on_demand,
            exclude,
            tail,
            ctx,
            get("weights", WEIGHTS),
            **map_kwargs,
        )
    hydrated = []
    for node in raw.get("nodes", []):
        row = con.execute("select * from tracks where id=?", (int(node["id"]),)).fetchone()
        if not row:
            continue
        tr = dict(public(row), why=node.get("why"))
        hydrated.append(
            {
                "id": int(node["id"]),
                "x": float(node["x"]),
                "y": float(node["y"]),
                "pinned": bool(node.get("pinned")),
                "cluster_id": node.get("cluster_id"),
                "region": str(node.get("region") or ""),
                "track": tr,
            }
        )
    return jsonify(
        nodes=hydrated,
        regions=raw.get("regions", []),
        mode=raw.get("mode", c["mode"]),
        vibe=raw.get("vibe", session_vibe_summary(con, ctx)),
        stats=raw.get("stats", {}),
    )


@app.get("/api/enrich/status")
def enrichment_status():
    return jsonify(enrich_status(db()))


@app.post("/api/enrich/run")
def enrichment_run():
    d = request.get_json(silent=True) or {}
    if not isinstance(d, dict):
        raise ValueError("Нужен JSON")
    limit = max(1, min(100, int(d.get("limit", 20))))
    con = db()
    result = enrich_once(con, limit=limit, permissions=get("permissions", {}))
    return jsonify(result=result, status=enrich_status(con))


@app.get("/api/gdrive/status")
def gdrive_status_endpoint():
    return jsonify(gdrive_status(db(), GDriveStorage.from_env()))


@app.post("/api/gdrive/sync")
def gdrive_sync_endpoint():
    storage = GDriveStorage.from_env()
    con = db()
    manifest = export_pending_manifest(con, DATA, storage)
    features = (
        sync_features_from_gdrive(con, DATA, storage)
        if storage and storage.is_configured()
        else {"imported": 0, "presets": False, "skipped": True}
    )
    return jsonify(manifest=manifest, features=features, status=gdrive_status(con, storage))


@app.post("/api/gdrive/prefetch")
def gdrive_prefetch_endpoint():
    d = request.get_json(silent=True) or {}
    if not isinstance(d, dict):
        raise ValueError("Нужен JSON")
    limit = max(1, min(50, int(d.get("limit", 10))))
    storage = GDriveStorage.from_env()
    con = db()
    stats = prefetch_batch(con, DATA, jobs, storage, limit=limit)
    return jsonify(**stats, status=gdrive_status(con, storage))


@app.get("/api/presets/clap")
def clap_presets_endpoint():
    return jsonify(
        presets=get_clap_presets(db()),
        localVibeUrl=bool(os.getenv("LOCAL_VIBE_URL")),
    )


@app.post("/api/presets/encode")
def encode_preset_prompt():
    base = (os.getenv("LOCAL_VIBE_URL") or "").strip().rstrip("/")
    if not base:
        raise ValueError("Локальный энкодер настроений (LOCAL_VIBE_URL) не настроен")
    scheme = urlsplit(base).scheme.lower()
    if scheme not in ("http", "https"):
        raise ValueError("Некорректный адрес LOCAL_VIBE_URL")
    text = str(json_body().get("text") or "").strip()[:300]
    if not text:
        raise ValueError("Опиши настроение текстом")
    req = Request(
        f"{base}/encode",
        data=json.dumps({"text": text}).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": "Muse/2.0"},
        method="POST",
    )
    try:
        with urlopen(req, timeout=5) as resp:
            payload = json.loads(resp.read(512 * 1024))
    except (OSError, ValueError) as err:
        raise ValueError("Энкодер настроений не отвечает") from err
    if not isinstance(payload, dict):
        raise ValueError("Некорректный ответ энкодера")
    vec = _parse_preset_vector(payload.get("vector"))
    if not vec:
        raise ValueError("Энкодер вернул пустой вектор")
    return jsonify(vector=vec, model=str(payload.get("model") or "clap")[:120])


REWARDS = {
    "like": 1,
    "dislike": 0,
    "more": 0.92,
    "less": 0.08,
    "finish": 0.68,
    "skip": 0.22,
    "repeat": 0.84,
    "play": None,
    "later": None,
    "known": None,
    "report": None,
    "unreport": None,
    "unlike": None,
    "restore": None,
    "progress": None,
    "leave": None,
}


def version(weights, reason):
    put("weights", weights)
    db().execute(
        "insert into versions(weights,at,reason) values(?,?,?)",
        (json.dumps(weights), time.time(), reason),
    )


@app.post("/api/event")
def event():
    d = json_body()
    i = int(d["id"])
    act = d["action"]
    reward = REWARDS[act]
    now = time.time()
    with db():
        db().execute("begin immediate")
        track(i)
        updates = dict(
            like="liked=1,disliked=0,skipped=0,candidate=0",
            unlike="liked=0",
            dislike="disliked=1,liked=0",
            restore="disliked=0,skipped=0",
            known="known=1",
            report="reported=1",
            unreport="reported=0",
        )
        if act in updates:
            db().execute(f"update tracks set {updates[act]} where id=?", (i,))
            if act == "like":
                library_cache().promote_liked(i)
        elif act in ("finish", "skip", "progress", "repeat", "leave"):
            db().execute(
                """update tracks set last=?,fraction=max(fraction,?),plays=plays+?,
                skipped=case when ? then ? else 0 end where id=?""",
                (
                    now,
                    clamp(d.get("fraction", 0)),
                    int(act in ("finish", "repeat")),
                    act == "skip",
                    now,
                    i,
                ),
            )
        if act == "progress" and d.get("position", 0) > 0:
            q_ids = [int(x) for x in d.get("queue", [])[:30]]
            allowed_ids = {str(i), *(str(x) for x in q_ids)}
            saved_feats = {}
            prev_resume = get("resume", None)
            if isinstance(prev_resume, dict) and isinstance(prev_resume.get("features"), dict):
                for k_tid, raw_f in prev_resume["features"].items():
                    sk = str(k_tid)
                    if sk in allowed_ids and isinstance(raw_f, dict):
                        clean_f = {fk: round(clamp(fv), 4) for fk, fv in raw_f.items() if fk in SIGNAL_KEYS}
                        if clean_f:
                            saved_feats[sk] = clean_f
            raw_qf = d.get("queueFeatures")
            if isinstance(raw_qf, dict):
                for k_tid, raw_f in raw_qf.items():
                    sk = str(k_tid)
                    if sk in allowed_ids and isinstance(raw_f, dict):
                        clean_f = {fk: round(clamp(fv), 4) for fk, fv in raw_f.items() if fk in SIGNAL_KEYS}
                        if clean_f:
                            saved_feats[sk] = clean_f
            if isinstance(d.get("features"), dict):
                clean_cur = {fk: round(clamp(fv), 4) for fk, fv in d["features"].items() if fk in SIGNAL_KEYS}
                if clean_cur:
                    saved_feats[str(i)] = clean_cur
            put(
                "resume",
                {
                    "id": i,
                    "ranges": [
                        [float(start), float(end)]
                        for start, end in d.get("ranges", [])[-128:]
                        if 0 <= start <= end <= 604800
                    ],
                    "position": round(float(d["position"]), 2),
                    "queue": q_ids,
                    "wave": bool(d.get("wave")),
                    "features": saved_feats,
                },
            )
        elif (
            act in ("finish", "skip", "repeat", "dislike", "report", "later", "less", "leave")
            and (get("resume", {}) or {}).get("id") == i
        ):
            put("resume", None)
        c = config(get("cfg", DEFAULT))
        f = {k: clamp(v) for k, v in d.get("features", {}).items() if k in SIGNAL_KEYS}
        f_weights = {k: v for k, v in f.items() if k in WEIGHTS}
        if act in ("finish", "skip", "repeat") and int(d.get("seeks", 0)) > 0:
            reward = 0.5 + (reward - 0.5) * 0.5
        if reward is not None and c["auto"] and c["feedback"] and f:
            if f_weights:
                version(learn(get("weights", WEIGHTS), f_weights, reward), act)
            update_bandit(db(), f, reward)
        raw_src = d.get("source")
        clean_src = None
        if isinstance(raw_src, dict):
            src_type = str(raw_src.get("type") or "").strip()[:32]
            src_name = str(raw_src.get("name") or "").strip()[:120]
            if src_type and src_name:
                clean_src = {"type": src_type, "name": src_name}
                if raw_src.get("id") is not None:
                    clean_src["id"] = str(raw_src["id"])[:120]
        details = dict(f)
        if clean_src:
            details["_source"] = clean_src
        if act == "play":
            db().execute("update tracks set last=? where id=?", (now, i))
            prev = db().execute(
                "select tid,at from events where action='play' order by id desc limit 1"
            ).fetchone()
            if prev is None or prev["tid"] != i or now - prev["at"] > 15:
                db().execute(
                    "insert into events(tid,action,at,reward,details) values(?,?,?,?,?)",
                    (i, act, now, reward, json.dumps(details)),
                )
        elif act not in ("progress", "leave"):
            db().execute(
                "insert into events(tid,action,at,reward,details) values(?,?,?,?,?)",
                (i, act, now, reward, json.dumps(details)),
            )
    return jsonify(track=public(track(i)), learned=get("weights", WEIGHTS))


_HISTORY_PRIORITY = {"finish": 3, "repeat": 3, "skip": 2, "play": 1}


@app.get("/api/history")
def history():
    con = db()
    offset = max(0, int(request.args.get("offset", 0)))
    limit = max(1, min(100, int(request.args.get("limit", 50))))
    raw = con.execute(
        """select e.tid,e.action,e.at,e.details from events e
           join tracks t on t.id=e.tid
           where e.action in ('play','finish','repeat','skip')
           order by e.id desc limit 1000"""
    ).fetchall()
    entries = []
    for row in raw:
        tid, action, at = row["tid"], row["action"], row["at"]
        try:
            src = json.loads(row["details"] or "{}").get("_source")
        except (ValueError, AttributeError):
            src = None
        if entries and entries[-1]["tid"] == tid and abs(entries[-1]["at"] - at) <= 600:
            if _HISTORY_PRIORITY.get(action, 0) > _HISTORY_PRIORITY.get(entries[-1]["action"], 0):
                entries[-1]["action"] = action
            if src and not entries[-1].get("source"):
                entries[-1]["source"] = src
            continue
        entries.append({"tid": tid, "action": action, "at": at, "source": src})
    if not entries:
        fallback = con.execute(
            "select * from tracks where last>0 order by last desc limit ? offset ?",
            (limit + 1, offset),
        ).fetchall()
        return jsonify(
            rows=[
                {"track": public(t), "at": t["last"], "action": "play", "source": None}
                for t in fallback[:limit]
            ],
            more=len(fallback) > limit,
        )
    page_items = entries[offset : offset + limit]
    more = len(entries) > offset + limit
    rows = []
    for item in page_items:
        t = con.execute("select * from tracks where id=?", (item["tid"],)).fetchone()
        if t:
            rows.append(
                {
                    "track": public(t),
                    "at": item["at"],
                    "action": item["action"],
                    "source": item.get("source"),
                }
            )
    return jsonify(rows=rows, more=more)


@app.post("/api/artist")
def rule():
    d = json_body()
    a = norm(d["artist"])
    if not a:
        raise ValueError("Нужно имя исполнителя")
    with db():
        if d["rule"] in ("block", "allow"):
            db().execute("insert or replace into artists values(?,?)", (a, d["rule"]))
        else:
            db().execute("delete from artists where artist=?", (a,))
    return state()


@app.post("/api/rollback")
def rollback():
    i = json_body()["id"]
    with db():
        row = db().execute("select weights from versions where id=?", (i,)).fetchone()
        if i and not row:
            abort(404)
        version(json.loads(row[0]) if i else WEIGHTS, "Откат")
    return state()


@app.get("/api/analysis")
def analysis():
    con = db()
    stats = {k: dict(count=0, likes=0, skips=0, error=0) for k in WEIGHTS}
    for action, r, f in con.execute(
        "select action,reward,details from events where reward is not null order by id desc limit 5000"
    ):
        for k, v in json.loads(f).items():
            if k not in stats:
                continue
            stats[k]["count"] += 1
            stats[k]["likes"] += int(action == "like")
            stats[k]["skips"] += int(action == "skip")
            stats[k]["error"] += (v - r) ** 2
    return jsonify(
        models=stats,
        versions=[dict(r) for r in con.execute("select * from versions order by id desc limit 30")],
        genres=[
            dict(r)
            for r in con.execute("""select json_extract(meta,'$.genre') genre,
            sum(at>unixepoch()-604800) current, sum(at<=unixepoch()-604800) previous
            from events join tracks on tracks.id=events.tid where at>unixepoch()-1209600 and
            action in ('finish','repeat') and genre is not null group by genre order by current desc limit 10""")
        ],
        history=[
            dict(r)
            for r in con.execute("""select action,artist,title,at from events join tracks on
            tracks.id=events.tid order by events.id desc limit 30""")
        ],
    )


@app.post("/api/attributes")
def attributes():
    d = json_body()
    t = track(int(d["id"]))
    m = json.loads(t["meta"])
    keys = {
        "genre",
        "language",
        "year",
        "energy",
        "valence",
        "popularity",
        "ai",
        "aiReason",
        "vocals",
        "youtube",
    }
    for key in keys:
        m.pop(key, None)
    m.update(metadata({k: v for k, v in d["meta"].items() if k in keys}))
    with db():
        db().execute("update tracks set meta=? where id=?", (json.dumps(m), t["id"]))
    return jsonify(public(track(t["id"])))


if __name__ == "__main__":
    from waitress import serve

    initialize()
    host = os.getenv("WAVE_HOST", "127.0.0.1")
    if host != "127.0.0.1" and not PASSWORD:
        raise SystemExit("Set WAVE_PASSWORD before exposing Wave")
    threading.Thread(target=process_jobs, args=(app.app_context, jobs), daemon=True).start()
    threading.Thread(target=process_enrichment, args=(app.app_context, db), daemon=True).start()
    threading.Thread(target=process_gdrive, args=(app.app_context, db, DATA, jobs), daemon=True).start()
    serve(
        app,
        host=host,
        port=int(os.getenv("PORT", "8765")),
        threads=8,
        max_request_body_size=151 * 1024**2,
    )
