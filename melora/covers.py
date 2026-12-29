"""Cover art extraction, downloading, upscaling, and atomic local storage."""

import base64
import logging
import re
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

import mutagen
import requests
from mutagen.flac import Picture

from .network import HEADERS

log = logging.getLogger(__name__)

COVER_EXTS = (".jpg", ".jpeg", ".png", ".webp")
MAX_COVER_BYTES = 5 * 1024 * 1024
_MIME_EXT = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}


def cover_dir(root: Path) -> Path:
    return root / "covers"


def cover_path(root: Path, track_id: int) -> Path | None:
    base = cover_dir(root)
    for ext in COVER_EXTS:
        candidate = base / f"{track_id}{ext}"
        if candidate.is_file():
            return candidate
    return None


def upscale_thumbnail(url: str) -> str:
    if not url:
        return ""
    if "googleusercontent.com" in url or "ggpht.com" in url:
        return re.sub(r"=w\d+-h\d+[^?#]*", "=w544-h544-l90-rj", url)
    if "sndcdn.com" in url:
        return re.sub(r"-(large|small|tiny|mini|t\d+x\d+)\.(jpg|jpeg|png|webp)", r"-t500x500.\2", url)
    return url


def _store_bytes(root: Path, track_id: int, ext: str, data: bytes) -> Path:
    folder = cover_dir(root)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{track_id}{ext}"
    with tempfile.NamedTemporaryFile(dir=folder, suffix=ext, delete=False) as tmp:
        temp = Path(tmp.name)
        try:
            tmp.write(data)
            tmp.flush()
            for old_ext in COVER_EXTS:
                old = folder / f"{track_id}{old_ext}"
                if old != target:
                    old.unlink(missing_ok=True)
            temp.replace(target)
        finally:
            temp.unlink(missing_ok=True)
    return target


def _ext_from_mime(content_type: str, fallback: str = ".jpg") -> str | None:
    mime = content_type.split(";", 1)[0].strip().lower()
    if mime in _MIME_EXT:
        return _MIME_EXT[mime]
    if mime.startswith("image/"):
        return fallback
    return None


def save_cover_url(root: Path, track_id: int, url: str) -> Path | None:
    if not url:
        return None
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname:
        return None
    try:
        with requests.get(url, headers=HEADERS, timeout=(4, 8), stream=True) as resp:
            if resp.status_code != 200:
                return None
            ext = _ext_from_mime(resp.headers.get("Content-Type", ""))
            if not ext:
                return None
            buf = bytearray()
            for chunk in resp.iter_content(64 * 1024):
                buf.extend(chunk)
                if len(buf) > MAX_COVER_BYTES:
                    return None
            if not buf:
                return None
            return _store_bytes(root, track_id, ext, bytes(buf))
    except (requests.RequestException, OSError) as exc:
        log.warning("Cover download failed for track %s: %s", track_id, type(exc).__name__)
        return None


def _embedded_image(audio) -> tuple[str, bytes] | None:
    if audio is None:
        return None
    tags = getattr(audio, "tags", None)
    if tags:
        for key, value in tags.items():
            if key.startswith("APIC") and getattr(value, "data", None):
                ext = _ext_from_mime(getattr(value, "mime", "image/jpeg"))
                if ext:
                    return ext, bytes(value.data)
        if "covr" in tags and tags["covr"]:
            item = tags["covr"][0]
            fmt = getattr(item, "imageformat", None)
            ext = ".png" if fmt == 14 else ".jpg"
            return ext, bytes(item)
        encoded = tags.get("metadata_block_picture")
        if encoded:
            pic = Picture(base64.b64decode(encoded[0]))
            ext = _ext_from_mime(pic.mime or "image/jpeg")
            if ext and pic.data:
                return ext, bytes(pic.data)
    pictures = getattr(audio, "pictures", None)
    if pictures:
        pic = pictures[0]
        ext = _ext_from_mime(getattr(pic, "mime", "image/jpeg"))
        if ext and getattr(pic, "data", None):
            return ext, bytes(pic.data)
    return None


def extract_embedded_cover(root: Path, track_id: int, audio_file: Path) -> Path | None:
    try:
        audio = mutagen.File(str(audio_file), easy=False)
        found = _embedded_image(audio)
        if not found:
            return None
        ext, data = found
        if len(data) > MAX_COVER_BYTES:
            return None
        return _store_bytes(root, track_id, ext, data)
    except (mutagen.MutagenError, OSError, ValueError, TypeError, AttributeError):
        return None
