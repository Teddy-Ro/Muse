import csv
import io
import json
import math
import re
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

import mutagen

from engine import clamp, norm

EXT = {".mp3", ".m4a", ".wav", ".flac", ".ogg", ".opus", ".aac", ".webm", ".mp4"}
SCHEMA = """
pragma journal_mode=WAL;
create table if not exists tracks(
 id integer primary key, artist text not null, title text not null, key text unique, meta text default '{}',
 path text default '', stream text default '', origin text, liked integer default 0,
 disliked integer default 0, reported integer default 0, known integer default 0,
 last real default 0, skipped real default 0, fraction real default 0, plays integer default 0
);
create table if not exists lists(id integer primary key, name text unique);
create table if not exists items(pid integer references lists on delete cascade,tid integer references tracks on delete cascade,unique(pid,tid));
create table if not exists artists(artist text primary key,rule text);
create table if not exists links(seed integer,candidate integer,strength real,primary key(seed,candidate));
create table if not exists events(id integer primary key,tid integer,action text,at real,reward real,details text);
create table if not exists versions(id integer primary key,weights text,at real,reason text);
create table if not exists settings(k text primary key,value text);
create table if not exists presets(name text primary key,value text);
create index if not exists recent on tracks(last);
create index if not exists item_track on items(tid);
"""


def split_line(line):
    parts = re.split(r"\s+[—–-]\s+|\t", line.strip(), maxsplit=1)
    if len(parts) == 2:
        return {"artist": parts[0], "title": parts[1]}
    return {}


def parse(text):
    text = text.lstrip("\ufeff").strip()
    if text.startswith(("[", "{")):
        raw = json.loads(text)
        if isinstance(raw, dict):
            raw = raw.get("tracks", raw.get("items", [raw]))
        if not isinstance(raw, list):
            raise ValueError("Нужен список треков")
        for t in raw:
            if isinstance(t, str):
                yield split_line(t)
            elif isinstance(t, dict):
                t = t.get("track", t)
                if not isinstance(t, dict):
                    continue
                a = t.get("artists", t.get("artist", ""))
                if isinstance(a, list):
                    a = ", ".join(str(x.get("name", "")) if isinstance(x, dict) else str(x) for x in a)
                yield dict(t, artist=a, title=t.get("title", t.get("name", "")))
    elif re.search(r"artist|исполнитель|артист", text.split("\n")[0], re.I) and re.search(
        "[;,\t]", text.split("\n")[0]
    ):
        header = text.split("\n")[0]
        delim = max(",;\t", key=header.count)
        aliases = {
            "artist name(s)": "artist",
            "artist name": "artist",
            "artists": "artist",
            "исполнитель": "artist",
            "артист": "artist",
            "трек": "title",
            "название": "title",
            "track name": "title",
            "track": "title",
            "name": "title",
        }
        for row in csv.DictReader(io.StringIO(text), delimiter=delim):
            yield {aliases.get(norm(k), norm(k)): v for k, v in row.items() if k and v}
    else:
        m3u = "#EXTINF:" in text
        for line in text.splitlines():
            if line.startswith("#EXTINF:"):
                yield split_line(line.partition(",")[2])
            elif not line.startswith("#") and not m3u:
                yield split_line(line)


def metadata(data):
    out = {}
    for k in ("genre", "language", "vocals", "album", "model", "mbid", "aiReason", "cohort"):
        if data.get(k):
            out[k] = str(data[k])[:300]
    if data.get("youtube") and re.fullmatch("[a-zA-Z0-9_-]{11}", str(data["youtube"])):
        out["youtube"] = str(data["youtube"])
    for k in ("energy", "valence", "popularity", "ai"):
        if data.get(k) not in (None, ""):
            out[k] = clamp(data[k])
    for k in ("year", "duration"):
        if data.get(k):
            out[k] = max(0, int(float(data[k])))
    for k in ("vector", "cf"):
        v = data.get(k)
        if isinstance(v, list) and 0 < len(v) <= 1024 and all(math.isfinite(float(x)) for x in v):
            out[k] = [float(x) for x in v]
    return out


def upsert(db, data, origin, path="", stream=""):
    artist = str(data.get("artist") or "").strip()[:300]
    title = str(data.get("title") or "").strip()[:300]
    if not artist or not title:
        return None
    key = norm(artist) + "\n" + norm(title)
    m = metadata(data)
    if origin == "jamendo":
        m["share"] = data["share"]
    row = db.execute(
        """insert into tracks(artist,title,key,meta,origin,path,stream) values(?,?,?,?,?,?,?)
        on conflict(key) do update set meta=json_patch(tracks.meta,excluded.meta),
        path=coalesce(nullif(excluded.path,''),tracks.path),stream=coalesce(nullif(excluded.stream,''),tracks.stream),
        origin=case when excluded.path!='' then excluded.origin
                    when excluded.origin='import' and tracks.origin='features' then excluded.origin
                    else tracks.origin end returning id""",
        (artist, title, key, json.dumps(m), origin, path, stream),
    ).fetchone()
    return row[0]


def audio_info(file, name):
    try:
        f = mutagen.File(file, easy=True)
        if f is None or not getattr(f, "info", None):
            raise ValueError()
        data = split_line(Path(name).stem)
        data.setdefault("artist", "Неизвестный артист")
        data.setdefault("title", Path(name).stem)
        for k in ("title", "artist", "genre", "album", "language", "date"):
            val = f.get(k)
            if val:
                data[k] = str(val[0])
        if data.get("date", "")[:4].isdigit():
            data["year"] = int(data["date"][:4])
        data["duration"] = round(f.info.length)
        return data
    except (mutagen.MutagenError, ValueError, TypeError, AttributeError, IndexError, KeyError) as err:
        raise ValueError("Не удалось разобрать аудиофайл") from err


def get_json(url, params):
    req = Request(url + "?" + urlencode(params), headers={"User-Agent": "WavePersonal/0.1"})
    with urlopen(req, timeout=8) as response:
        return json.loads(response.read(2_000_000))


def related(artist, title):
    host = "https://labs.api.listenbrainz.org/"
    hits = get_json(host + "recording-search/json", {"query": artist + " " + title})
    match = next(
        (
            x
            for x in hits
            if norm(x["artist_credit_name"]) == norm(artist) and norm(x["recording_name"]) == norm(title)
        ),
        None,
    )
    if not match:
        return []
    results = {}
    for days in (9000, 7500):
        rows = get_json(
            host + "similar-recordings/json",
            {
                "recording_mbids": match["recording_mbid"],
                "algorithm": f"session_based_days_{days}_session_300_contribution_5_threshold_15_limit_50_skip_30",
            },
        )
        peak = max([1] + [x["score"] for x in rows])
        for x in rows:
            k = x["recording_mbid"]
            val = x["score"] / peak
            if k not in results or val > results[k][1]:
                results[k] = (
                    dict(
                        artist=x["artist_credit_name"],
                        title=x["recording_name"],
                        mbid=k,
                        album=x.get("release_name"),
                    ),
                    val,
                )
    return list(results.values())


def jamendo(client_id, query):
    response = get_json(
        "https://api.jamendo.com/v3.0/tracks/",
        dict(
            client_id=client_id,
            format="json",
            limit=35,
            search=query,
            include="musicinfo",
            audioformat="mp32",
            type="single albumtrack",
        ),
    )
    if response.get("headers", {}).get("status") == "failed":
        raise ValueError("Jamendo отклонил запрос. Проверь Client ID.")
    for x in response["results"]:
        info = x.get("musicinfo") or {}
        url = x["audio"]
        if not url.startswith("https://") or not (urlsplit(url).hostname or "").endswith(".jamendo.com"):
            continue
        share = "https://www.jamendo.com/track/" + str(int(x["id"]))
        yield (
            dict(
                artist=x["artist_name"],
                title=x["name"],
                duration=x["duration"],
                share=share,
                genre=", ".join(info.get("tags", {}).get("genres", [])),
                language=info.get("lang"),
                year=(x.get("releasedate") or "")[:4],
            ),
            url,
        )
