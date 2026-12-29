import hashlib
import hmac
import json
import os
import secrets
import shutil
import sqlite3
import tempfile
import threading
import time
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

from flask import Flask, abort, g, jsonify, request, send_file, session
from werkzeug.exceptions import HTTPException

from engine import DEFAULT, MODES, WEIGHTS, clamp, config, learn, norm, rank
from library import EXT, SCHEMA, audio_info, jamendo, metadata, parse, related, upsert

ROOT = Path(__file__).resolve().parent
DATA = Path(os.getenv("WAVE_DATA", ROOT / "data")).resolve()
CLOUD = os.getenv("WAVE_LIBRARY")
PASSWORD = os.getenv("WAVE_PASSWORD")
CLIENT = os.getenv("JAMENDO_CLIENT_ID")
LIMIT = int(os.getenv("WAVE_CACHE_MB", "5120")) * 1024**2
app = Flask(__name__)
app.config.update(
    SECRET_KEY=secrets.token_hex(32),
    MAX_CONTENT_LENGTH=150 * 1024**2,
    SESSION_COOKIE_SAMESITE="Strict",
    SESSION_COOKIE_SECURE=bool(os.getenv("WAVE_HTTPS")),
)
cache_lock = threading.Lock()
rank_lock = threading.Lock()


def initialize():
    for folder in (DATA, DATA / "files", DATA / "cache"):
        folder.mkdir(exist_ok=True, parents=True)
    with closing(sqlite3.connect(DATA / "wave.db")) as db:
        db.executescript(SCHEMA)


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
        playable=bool(t["path"] or t["stream"] and allowed_stream()),
        cloud=t["path"].startswith("cloud/"),
    )


def json_body():
    d = request.get_json()
    if not isinstance(d, dict):
        raise ValueError("Нужен JSON")
    return d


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
        "img-src 'self' data:; frame-src https://www.youtube-nocookie.com"
    )
    if request.path.startswith("/api/"):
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


@app.get("/api/state")
def state():
    con = db()
    stats = con.execute(
        """select count(*) total, count(case when path!='' or (stream!='' and ?) then 1 end) playable,
        coalesce(sum(liked),0) likes, coalesce(sum(plays),0) plays from tracks""",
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
        lists=[
            dict(x)
            for x in con.execute(
                "select id,name,count(tid) n from lists left join items on id=pid group by id order by id desc"
            )
        ],
        presets={k: json.loads(v) for k, v in con.execute("select * from presets")},
        rules=dict(con.execute("select * from artists")),
        cloud=bool(CLOUD),
        jamendo=bool(CLIENT),
        cache=LIMIT // 1024**2,
    )


@app.post("/api/settings")
def settings():
    d = json_body()
    with db():
        if "cfg" in d:
            put("cfg", config(d["cfg"]))
        if "permissions" in d:
            put(
                "permissions",
                {k: bool(d["permissions"].get(k)) for k in ("listenbrainz", "jamendo", "youtube")},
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
    rows = []
    for i in [saved["id"], *saved["queue"]]:
        t = track(i)
        if t["disliked"] or t["reported"] or norm(t["artist"]) in blocked:
            continue
        item = public(t)
        if item["playable"]:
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
    kind = a.get("kind")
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
    rows = (
        db()
        .execute(
            f"select * from tracks where {' and '.join(cond)} order by {sort} limit 51 offset ?",
            [*params, offset],
        )
        .fetchall()
    )
    return jsonify(rows=[public(t) for t in rows[:50]], more=len(rows) > 50)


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
        elif d.get("id"):
            sql = (
                "delete from items where pid=? and tid=?"
                if d.get("remove")
                else "insert or ignore into items values(?,?)"
            )
            db().execute(sql, (pid, d["id"]))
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
    return jsonify(count=len(ids), seed=start if demo else None, pid=pid)


@app.post("/api/features")
def import_features():
    """An enrichment file is not a playlist and must not change familiarity or preferences."""
    stream = request.files["file"].stream
    count = 0
    with db():
        lines = iter(lambda: stream.readline(256 * 1024 + 1), b"")
        for n, line in enumerate(lines, 1):
            if len(line) > 256 * 1024:
                raise ValueError(f"Строка {n} длиннее 256 КиБ. Изменения отменены.")
            if not line.strip():
                continue
            try:
                data = json.loads(line)
                if not isinstance(data, dict) or not upsert(db(), data, "features"):
                    raise ValueError()
            except (ValueError, TypeError, AttributeError, OverflowError) as err:
                raise ValueError(f"Проверь строку {n} файла признаков. Изменения отменены.") from err
            count += 1
        if not count:
            raise ValueError("Файл признаков пуст")
    return jsonify(count=count)


@app.post("/api/upload")
def upload():
    f = request.files["file"]
    ext = Path(f.filename).suffix.lower()
    if ext not in EXT:
        raise ValueError("Нужен поддерживаемый аудиофайл")
    with tempfile.NamedTemporaryFile(dir=DATA, suffix=ext, delete=False) as file:
        temp = Path(file.name)
        f.save(file)
    try:
        info = audio_info(str(temp), f.filename)
        with temp.open("rb") as fh:
            name = hashlib.file_digest(fh, "sha256").hexdigest() + ext
        path = "files/" + name
        with db():
            if request.form.get("id"):
                t = track(int(request.form["id"]))
                info.update(artist=t["artist"], title=t["title"])
            i = upsert(db(), info, "file", path)
            temp.replace(DATA / path)
        return jsonify(public(track(i)))
    finally:
        temp.unlink(missing_ok=True)


def resolve(t):
    path = t["path"]
    if not path.startswith("cloud/"):
        return DATA / path
    if not CLOUD:
        abort(404)
    src = (Path(CLOUD) / path[6:]).resolve()
    if not src.is_relative_to(Path(CLOUD).resolve()):
        abort(403)
    cache = DATA / "cache"
    dst = cache / (str(t["id"]) + src.suffix.lower())
    with cache_lock:
        if dst.is_file():
            dst.touch()
            return dst
        if not src.is_file():
            abort(404)
        size = src.stat().st_size
        if size > LIMIT:
            return src
        pins = {str(x[0]) for x in db().execute("select id from tracks where liked")}
        files = sorted(cache.glob("*"), key=lambda p: p.stat().st_mtime)
        total = sum(p.stat().st_size for p in files)
        for f in files:
            if total + size <= LIMIT:
                break
            if f.stem not in pins:
                total -= f.stat().st_size
                f.unlink()
        if total + size > LIMIT or shutil.disk_usage(DATA).free < size + 100 * 1024**2:
            return src
        with tempfile.NamedTemporaryFile(dir=DATA, delete=False) as tmp:
            try:
                with src.open("rb") as inp:
                    shutil.copyfileobj(inp, tmp)
                tmp.flush()
                Path(tmp.name).replace(dst)
            finally:
                Path(tmp.name).unlink(missing_ok=True)
        return dst


@app.get("/api/play/<int:i>")
def play(i):
    t = track(i)
    if t["path"]:
        file = resolve(t)
        if file.is_file():
            return send_file(file, conditional=True)
    if t["stream"] and get("permissions", {}).get("jamendo"):
        return app.redirect(t["stream"])
    abort(404)


@app.post("/api/scan")
def scan():
    if not CLOUD or not Path(CLOUD).is_dir():
        raise ValueError("Настрой WAVE_LIBRARY на сервере")
    n = 0
    base = Path(CLOUD).resolve()
    for p in base.rglob("*"):
        if p.suffix.lower() not in EXT or not p.resolve().is_relative_to(base):
            continue
        try:
            info = audio_info(str(p), p.name)
            with db():
                i = upsert(db(), info, "cloud", "cloud/" + str(p.relative_to(base)))
                with cache_lock:
                    (DATA / "cache" / (str(i) + p.suffix.lower())).unlink(missing_ok=True)
                n += 1
        except (ValueError, OSError):
            continue
    return jsonify(count=n)


@app.post("/api/seeds")
def suggest_seeds():
    """Preview the exact outgoing titles before any external request."""
    cfg = config(json_body()["cfg"])
    con = db()
    source = cfg["source"]
    where = "(t.liked or t.last>0 or t.origin in ('file','cloud','import') or exists(select 1 from items where tid=t.id))"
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
    if source == "recent":
        where = "t.last>0"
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
        if source != "artist" and any(s["artist"] == row["artist"] for s in seeds):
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
                for data, strength in pairs:
                    i = upsert(db(), data, "listenbrainz")
                    db().execute("insert or replace into links values(?,?,?)", (t["id"], i, strength))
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


@app.post("/api/wave")
def wave():
    d = json_body()
    c = config(d["cfg"])
    con = db()
    audio = d.get("audio", True)
    exclude = {int(i) for i in d.get("exclude", [])[:2000]}
    if audio and not get("permissions", {}).get("jamendo"):
        exclude.update(x[0] for x in con.execute("select id from tracks where path='' and stream!=''"))
    with rank_lock, con:
        # The compact catalogue scan and streamed candidate scan need a consistent snapshot.
        con.execute("begin")
        rows, stats = rank(
            con,
            c,
            audio,
            exclude,
            d.get("tail", [])[-100:],
            [(int(i), float(v)) for i, v in d.get("context", [])[-10:]],
            30,
            get("weights", WEIGHTS),
        )
    return jsonify(rows=[dict(public(track(row["id"])), why=row) for row in rows], stats=stats)


REWARDS = {
    "like": 1,
    "dislike": 0,
    "more": 0.92,
    "less": 0.08,
    "finish": 0.68,
    "skip": 0.22,
    "repeat": 0.84,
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
            like="liked=1,disliked=0,skipped=0",
            unlike="liked=0",
            dislike="disliked=1,liked=0",
            restore="disliked=0,skipped=0",
            known="known=1",
            report="reported=1",
            unreport="reported=0",
        )
        if act in updates:
            db().execute(f"update tracks set {updates[act]} where id=?", (i,))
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
                    "queue": [int(x) for x in d.get("queue", [])[:30]],
                    "wave": bool(d.get("wave")),
                },
            )
        elif (
            act in ("finish", "skip", "repeat", "dislike", "report", "later", "less", "leave")
            and (get("resume", {}) or {}).get("id") == i
        ):
            put("resume", None)
        c = config(get("cfg", DEFAULT))
        f = {k: clamp(v) for k, v in d.get("features", {}).items() if k in WEIGHTS}
        if act in ("finish", "skip", "repeat") and int(d.get("seeks", 0)) > 0:
            reward = 0.5 + (reward - 0.5) * 0.5
        if reward is not None and c["auto"] and c["feedback"] and f:
            version(learn(get("weights", WEIGHTS), f, reward), act)
        if act not in ("progress", "leave"):
            db().execute(
                "insert into events(tid,action,at,reward,details) values(?,?,?,?,?)",
                (i, act, now, reward, json.dumps(f)),
            )
    return jsonify(track=public(track(i)), learned=get("weights", WEIGHTS))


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
    serve(
        app,
        host=host,
        port=int(os.getenv("PORT", "8765")),
        threads=4,
        max_request_body_size=151 * 1024**2,
    )
