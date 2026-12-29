"""Network adapters. Credentials and download URLs never come from browser input."""

import os
import re
import time
from collections import OrderedDict
from functools import partial
from pathlib import Path
from threading import Lock
from urllib.parse import urlsplit

import requests
import yt_dlp
from yt_dlp.utils import DownloadError, ExtractorError
from ytmusicapi import YTMusic
from ytmusicapi.exceptions import YTMusicError

from library import EXT, jamendo

from .covers import upscale_thumbnail
from .matching import Download, Hit, Provider, Recording, Stream, Video, YtDlpAsset
from .network import HEADERS, ProviderError, Throttled, check_response

DOWNLOAD_PROVIDERS = frozenset({"subsonic", "soundcloud", "ytmusic", "ytsearch", "openverse"})
CACHE_PROVIDERS = frozenset({"soundcloud", "ytmusic", "ytsearch"})


class Catalogue:
    """Reuse an interactive result when the user chooses it. Expired entries can be searched again."""

    def __init__(self, providers: dict[str, Provider]):
        self.providers = providers
        self.results = OrderedDict()
        self.lock = Lock()
        self.paused = {}

    def pause(self, source, seconds):
        with self.lock:
            self.paused[source] = time.monotonic() + seconds

    def search(self, source, query):
        key = source, query
        with self.lock:
            remaining = self.paused.get(source, 0) - time.monotonic()
            if remaining > 0:
                raise Throttled(int(remaining) + 1)
            entry = self.results.get(key)
            if entry and entry[0] > time.monotonic():
                return entry[1]
        try:
            hits = list(self.providers[source].search(query))
        except Throttled as exc:
            self.pause(source, exc.seconds)
            raise
        except ProviderError:
            raise
        except (
            YTMusicError,
            DownloadError,
            ExtractorError,
            OSError,
            LookupError,
            TypeError,
            AttributeError,
            ValueError,
        ) as exc:
            raise ProviderError("Источник не ответил или изменил формат данных") from exc
        if hits:
            with self.lock:
                self.results[key] = time.monotonic() + 600, hits
                self.results.move_to_end(key)
                if len(self.results) > 32:
                    self.results.popitem(last=False)
        return hits


def read_json(url, params):
    with requests.get(url, params=params, headers=HEADERS, timeout=(4, 10), allow_redirects=False) as r:
        check_response(r)
        return r.json()


def _best_thumb(row: dict) -> str:
    thumbs = row.get("thumbnails") or []
    url = (thumbs[-1].get("url") if thumbs else "") or row.get("thumbnail") or ""
    return upscale_thumbnail(url)


def _ytdlp_flat_search(query: str) -> list[dict]:
    opts = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "extract_flat": "in_playlist",
        "socket_timeout": 10,
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(query, download=False) or {}
    return [entry for entry in (info.get("entries") or []) if isinstance(entry, dict)]


class ArtistAndTitle:
    def query(self, song):
        return f"{song.artist} {song.title}"


class SoundCloud(ArtistAndTitle):
    name = "soundcloud"

    def search(self, query):
        for row in _ytdlp_flat_search(f"scsearch10:{query}"):
            duration = round(float(row.get("duration") or 0))
            # Skip SoundCloud Go+ 30-second previews so full tracks are preferred.
            if 28 <= duration <= 32:
                continue
            url = row.get("url") or row.get("webpage_url") or ""
            artist = row.get("uploader") or row.get("channel") or ""
            title = row.get("title") or ""
            if not url or not artist or not title:
                continue
            ref = str(row.get("id") or url)
            cover = _best_thumb(row)
            song = Recording(artist, title, duration, cover_url=cover)
            yield Hit(song, ref, YtDlpAsset(url, cover))


class YouTubeMusic(ArtistAndTitle):
    name = "ytmusic"

    def search(self, query):
        with requests.Session() as session:
            session.request = partial(session.request, timeout=(4, 10))
            rows = YTMusic(requests_session=session).search(query, filter="songs", limit=12)
        for row in rows[:12]:
            ref = row.get("videoId") or ""
            artist = ", ".join(a["name"] for a in row.get("artists") or [] if a.get("name"))
            if artist and row.get("title") and re.fullmatch(r"[a-zA-Z0-9_-]{11}", ref):
                album = (row.get("album") or {}).get("name") or ""
                cover = _best_thumb(row)
                song = Recording(artist, row["title"], int(row.get("duration_seconds") or 0), album, cover)
                url = f"https://music.youtube.com/watch?v={ref}"
                yield Hit(song, ref, YtDlpAsset(url, cover))


class YouTubeSearch(ArtistAndTitle):
    name = "ytsearch"

    def search(self, query):
        for row in _ytdlp_flat_search(f"ytsearch6:{query}"):
            duration = round(float(row.get("duration") or 0))
            if duration <= 0 or duration > 900:
                continue
            ref = str(row.get("id") or "")
            url = row.get("url") or (f"https://www.youtube.com/watch?v={ref}" if ref else "")
            artist = row.get("uploader") or row.get("channel") or ""
            title = row.get("title") or ""
            if not url or not artist or not title or not ref:
                continue
            cover = _best_thumb(row)
            song = Recording(artist, title, duration, cover_url=cover)
            yield Hit(song, ref, YtDlpAsset(url, cover))


class YouTube(ArtistAndTitle):
    name = "youtube"

    def search(self, query):
        with requests.Session() as session:
            session.request = partial(session.request, timeout=(4, 10))
            rows = YTMusic(requests_session=session).search(query, filter="songs", limit=12)
        for row in rows[:12]:
            ref = row.get("videoId") or ""
            artist = ", ".join(a["name"] for a in row.get("artists") or [] if a.get("name"))
            if artist and row.get("title") and re.fullmatch(r"[a-zA-Z0-9_-]{11}", ref):
                album = (row.get("album") or {}).get("name") or ""
                cover = _best_thumb(row)
                song = Recording(artist, row["title"], int(row.get("duration_seconds") or 0), album, cover)
                yield Hit(song, ref, Video(ref))


class Jamendo(ArtistAndTitle):
    name = "jamendo"

    def __init__(self, client):
        self.client = client

    def search(self, query):
        for row, url in jamendo(self.client, query):
            song = Recording(row["artist"], row["title"], int(row["duration"]))
            yield Hit(song, row["share"].rsplit("/", 1)[-1], Stream(url, row["share"]))


class Openverse:
    name = "openverse"

    def query(self, song):
        # Commons often indexes the artist only in the creator field.
        return song.title

    def search(self, query):
        params = {"q": query, "license": "cc0", "source": "wikimedia_audio", "page_size": 20}
        data = read_json("https://api.openverse.org/v1/audio/", params)
        for row in data["results"]:
            if row.get("source") != "wikimedia_audio" or row.get("license") != "cc0":
                continue
            if not (row.get("license_url") or "").startswith(
                "https://creativecommons.org/publicdomain/zero/1.0/"
            ):
                continue
            url = row.get("url") or ""
            if not url.startswith("https://upload.wikimedia.org/wikipedia/commons/"):
                continue
            suffix = Path(urlsplit(url).path).suffix.lower()
            if suffix not in EXT or not row.get("creator") or not row.get("title"):
                continue
            song = Recording(row["creator"], row["title"], round((row.get("duration") or 0) / 1000))
            yield Hit(song, row["id"], Download(url, suffix))


class Subsonic(ArtistAndTitle):
    name = "subsonic"

    def __init__(self, base_url, api_key):
        url = urlsplit(base_url)
        local = url.scheme == "http" and url.hostname in ("localhost", "127.0.0.1", "::1")
        if (
            not url.hostname
            or url.username
            or url.query
            or url.fragment
            or not (local or url.scheme == "https")
        ):
            raise ValueError("Для OpenSubsonic укажи HTTPS или локальный адрес")
        self.base = base_url.rstrip("/") + "/rest/"
        self.params = {"apiKey": api_key, "c": "Melora", "v": "1.16.1", "f": "json"}

    def search(self, query):
        params = dict(self.params, query=query, artistCount=0, albumCount=0, songCount=20)
        response = read_json(self.base + "search3", params)["subsonic-response"]
        if response["status"] != "ok":
            raise ProviderError("Проверь доступ к OpenSubsonic")
        for row in (response.get("searchResult3") or {}).get("song", []):
            ext = "." + (row.get("suffix") or "").lower()
            if ext not in EXT or row.get("isVideo") or not row.get("artist") or not row.get("title"):
                continue
            song = Recording(
                row["artist"], row["title"], int(row.get("duration") or 0), row.get("album") or ""
            )
            ref = str(row["id"])
            yield Hit(song, ref, Download(self.base + "download", ext, dict(self.params, id=ref)))


def configured(client):
    sources = []
    url, key = os.getenv("SUBSONIC_URL"), os.getenv("SUBSONIC_API_KEY")
    if url and key:
        sources.append(Subsonic(url, key))
    sources.append(SoundCloud())
    sources.append(YouTubeMusic())
    sources.append(YouTubeSearch())
    sources.append(Openverse())
    if client:
        sources.append(Jamendo(client))
    sources.append(YouTube())
    return {s.name: s for s in sources}
