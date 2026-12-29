"""Validate and stage incoming audio before publishing local or cached files."""

import hashlib
import os
import shutil
import tempfile
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import requests
import yt_dlp
from yt_dlp.utils import DownloadError, ExtractorError

from library import EXT, audio_info

from .covers import upscale_thumbnail
from .matching import Download, YtDlpAsset, same_length
from .network import HEADERS, ProviderError, Throttled, check_response

MAX_AUDIO = 150 * 1024**2
YTDLP_FORMAT = (
    "bestaudio[ext=m4a]/bestaudio[ext=mp3]/bestaudio[ext=ogg]/"
    "bestaudio[ext=opus]/bestaudio[ext=webm]/bestaudio"
)
_BOT_CHECK_MARKERS = ("sign in to confirm", "not a bot", "cookies-from-browser", "use --cookies")


@dataclass
class StagedAudio:
    temp: Path
    relative: str
    info: dict
    cover_url: str = ""

    def publish(self, root: Path) -> None:
        self.temp.replace(root / self.relative)

    def publish_to(self, target: Path) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        self.temp.replace(target)


@contextmanager
def stage(root, name, chunks):
    suffix = Path(name).suffix.lower()
    if suffix not in EXT:
        raise ValueError("Нужен поддерживаемый аудиофайл")
    digest = hashlib.sha256()
    with tempfile.NamedTemporaryFile(dir=root, suffix=suffix, delete=False) as file:
        temp = Path(file.name)
        try:
            for chunk in chunks:
                if file.tell() + len(chunk) > MAX_AUDIO:
                    raise ValueError("Файл больше 150 МиБ")
                file.write(chunk)
                digest.update(chunk)
            file.close()
            info = audio_info(str(temp), name)
            yield StagedAudio(temp, "files/" + digest.hexdigest() + suffix, info)
        finally:
            temp.unlink(missing_ok=True)


@contextmanager
def download(root, asset: Download, duration):
    deadline = time.monotonic() + 120
    with requests.get(
        asset.url, params=asset.params, stream=True, allow_redirects=False, headers=HEADERS, timeout=(5, 15)
    ) as r:
        check_response(r)
        if r.headers.get("Content-Type", "").startswith(("text/", "application/json")):
            raise ProviderError("Источник не отдал аудио")
        size = int(r.headers.get("Content-Length", 0))
        if size > MAX_AUDIO or shutil.disk_usage(root).free < (size or MAX_AUDIO) + 100 * 1024**2:
            raise ProviderError("Недостаточно места или слишком большой файл")

        def chunks():
            for block in r.iter_content(64 * 1024):
                if time.monotonic() > deadline:
                    raise TimeoutError()
                yield block

        with stage(root, "audio" + asset.suffix, chunks()) as file:
            if not file.info["duration"] or not same_length(file.info["duration"], duration):
                raise ProviderError("Длительность файла не совпадает с записью")
            yield file


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(64 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _ytdlp_base_options() -> dict:
    opts: dict = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "noplaylist": True,
        "socket_timeout": 15,
        "retries": 2,
    }
    cookies = os.getenv("YTDLP_COOKIES")
    if cookies and Path(cookies).is_file():
        opts["cookiefile"] = cookies
    if shutil.which("node"):
        opts["js_runtimes"] = {"node": {}}
    return opts


def _ytdlp_options(tmpdir: Path) -> dict:
    return {
        **_ytdlp_base_options(),
        "format": YTDLP_FORMAT,
        "outtmpl": str(tmpdir / "track.%(ext)s"),
        "max_filesize": MAX_AUDIO,
        "concurrent_fragment_downloads": 8,
    }


def parse_ytdlp_error(exc: Exception) -> ProviderError:
    message = str(exc).casefold()
    if any(marker in message for marker in _BOT_CHECK_MARKERS):
        return Throttled(300, "YouTube требует cookies (YTDLP_COOKIES)")
    if "drm protected" in message or "drm" in message:
        return ProviderError("Запись защищена DRM")
    if "did not get any data blocks" in message:
        return ProviderError("Источник не отдал фрагменты аудио")
    return ProviderError("Не удалось скачать аудио из источника")


def _parse_ytdlp_error(exc: Exception) -> ProviderError:
    return parse_ytdlp_error(exc)


def _extract_ytdlp_info(file_path: Path, extracted: dict) -> dict:
    suffix = file_path.suffix.lower()
    fallback_duration = round(float(extracted.get("duration") or 0))
    try:
        info = audio_info(str(file_path), file_path.name)
    except ValueError:
        if suffix != ".webm" or not fallback_duration:
            raise
        info = {"duration": fallback_duration}
    # Fragmented HLS fMP4 (.m4a from SoundCloud) reports 0.0 in mutagen without remux.
    if not info.get("duration") and fallback_duration:
        info["duration"] = fallback_duration
    return info


@contextmanager
def download_ytdlp(root: Path, asset: YtDlpAsset, duration: int):
    if shutil.disk_usage(root).free < 150 * 1024**2:
        raise ProviderError("Недостаточно места на диске")
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        tmpdir = Path(tmp)
        try:
            with yt_dlp.YoutubeDL(_ytdlp_options(tmpdir)) as ydl:
                extracted = ydl.extract_info(asset.url, download=True) or {}
        except (DownloadError, ExtractorError) as exc:
            raise _parse_ytdlp_error(exc) from None
        files = [p for p in tmpdir.iterdir() if p.is_file() and p.suffix.lower() in EXT]
        if not files:
            raise ProviderError("Источник не отдал поддерживаемый аудиофайл")
        file_path = max(files, key=lambda p: p.stat().st_size)
        if file_path.stat().st_size > MAX_AUDIO:
            raise ProviderError("Файл больше 150 МиБ")
        info = _extract_ytdlp_info(file_path, extracted)
        if not info.get("duration") or not same_length(info["duration"], duration, tolerance=12):
            raise ProviderError("Длительность файла не совпадает с записью")
        cover_url = upscale_thumbnail(asset.cover_url or extracted.get("thumbnail") or "")
        relative = "files/" + _hash_file(file_path) + file_path.suffix.lower()
        yield StagedAudio(file_path, relative, info, cover_url)
