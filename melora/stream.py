"""Progressive audio streaming with background download into local cache."""

import hashlib
import logging
import re
import shutil
import tempfile
import threading
from collections import deque
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urljoin

import requests
import yt_dlp
from yt_dlp.utils import DownloadError, ExtractorError

from library import EXT

from .audio import (
    MAX_AUDIO,
    YTDLP_FORMAT,
    StagedAudio,
    _ytdlp_base_options,
    parse_ytdlp_error,
)
from .covers import upscale_thumbnail
from .matching import YtDlpAsset
from .network import HEADERS, ProviderError

log = logging.getLogger(__name__)

MIME_BY_EXT = {
    ".m4a": "audio/mp4",
    ".mp4": "audio/mp4",
    ".mp3": "audio/mpeg",
    ".ogg": "audio/ogg",
    ".opus": "audio/opus",
    ".webm": "audio/webm",
    ".wav": "audio/wav",
    ".flac": "audio/flac",
    ".aac": "audio/aac",
}
_HLS_PROTOCOLS = frozenset({"m3u8", "m3u8_native"})
_HTTP_PROTOCOLS = frozenset({"http", "https"})
_EXT_MAP_RE = re.compile(r'#EXT-X-MAP:URI="([^"]+)"')
_INITIAL_HTTP_READY = 64 * 1024


def resolve_stream_info(asset: YtDlpAsset) -> dict:
    """Resolve direct media format URL and protocol without downloading the track."""
    opts = {**_ytdlp_base_options(), "format": YTDLP_FORMAT}
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(asset.url, download=False) or {}
    except (DownloadError, ExtractorError) as exc:
        raise parse_ytdlp_error(exc) from None
    fmt_url = info.get("url") or ""
    ext = "." + str(info.get("ext") or "").lower().lstrip(".")
    protocol = str(info.get("protocol") or "").lower()
    if not fmt_url or ext not in EXT or protocol not in (_HLS_PROTOCOLS | _HTTP_PROTOCOLS):
        raise ProviderError("Источник не отдал потоковый формат")
    return {
        "url": fmt_url,
        "ext": ext,
        "protocol": protocol,
        "headers": dict(info.get("http_headers") or HEADERS),
        "duration": round(float(info.get("duration") or 0)),
        "cover_url": upscale_thumbnail(asset.cover_url or info.get("thumbnail") or ""),
        "album": str(info.get("album") or "")[:300],
    }


def _parse_hls_manifest(manifest_url: str, text: str) -> tuple[str | None, list[str]]:
    init_url: str | None = None
    segments: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#EXT-X-MAP:"):
            match = _EXT_MAP_RE.search(line)
            if match:
                init_url = urljoin(manifest_url, match.group(1))
        elif not line.startswith("#"):
            segments.append(urljoin(manifest_url, line))
    return init_url, segments


def _fetch_bytes(url: str, headers: dict, timeout=(4, 15)) -> bytes:
    with requests.get(url, headers=headers, timeout=timeout) as resp:
        if resp.status_code != 200:
            raise ProviderError(f"Источник вернул HTTP {resp.status_code}")
        return resp.content


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(64 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


class ActiveStream:
    """Downloads an HLS or HTTP audio track in the background while serving live chunks."""

    def __init__(
        self,
        tid: int,
        root: Path,
        info: dict,
        source: str,
        on_complete: Callable[["ActiveStream", StagedAudio], None],
        on_finish: Callable[["ActiveStream"], None],
    ):
        self.tid = tid
        self.root = root
        self.ext = info["ext"]
        self.mime = MIME_BY_EXT.get(self.ext, "application/octet-stream")
        self.duration = int(info.get("duration") or 0)
        self.cover_url = info.get("cover_url") or ""
        self.album = info.get("album") or ""
        self.source = source
        self._on_complete = on_complete
        self._on_finish = on_finish
        self._url = info["url"]
        self._protocol = info["protocol"]
        self._headers = info.get("headers") or HEADERS
        self.written = 0
        self.done = False
        self.failed = ""
        self._cond = threading.Condition()
        self._ready = threading.Event()
        with tempfile.NamedTemporaryFile(dir=root, suffix=self.ext, delete=False) as tmp:
            self.temp_path = Path(tmp.name)
        self._thread = threading.Thread(target=self._run, name=f"stream-{tid}", daemon=True)

    def start(self) -> "ActiveStream":
        self._thread.start()
        return self

    def wait_ready(self, timeout: float = 15.0) -> bool:
        self._ready.wait(timeout=timeout)
        with self._cond:
            return self.written > 0 and not self.failed

    def wait_done(self, timeout: float = 90.0) -> bool:
        deadline = threading.Event()
        self._thread.join(timeout=timeout)
        with self._cond:
            return self.done and not self.failed and not deadline.is_set()

    def _append(self, fh, data: bytes, mark_ready: bool = False) -> None:
        if not data:
            return
        if self.written + len(data) > MAX_AUDIO:
            raise ProviderError("Файл больше 150 МиБ")
        fh.write(data)
        fh.flush()
        with self._cond:
            self.written += len(data)
            if mark_ready or self.written >= _INITIAL_HTTP_READY:
                self._ready.set()
            self._cond.notify_all()

    def _download_hls(self, fh) -> None:
        manifest = _fetch_bytes(self._url, self._headers, timeout=(4, 10)).decode("utf-8", "replace")
        init_url, segments = _parse_hls_manifest(self._url, manifest)
        if not segments:
            raise ProviderError("Плейлист потока пуст")
        if init_url:
            self._append(fh, _fetch_bytes(init_url, self._headers))
        self._append(fh, _fetch_bytes(segments[0], self._headers), mark_ready=True)
        rest = segments[1:]
        if not rest:
            return
        with ThreadPoolExecutor(max_workers=4) as pool:
            window = deque()
            next_idx = 0
            while next_idx < len(rest) or window:
                while next_idx < len(rest) and len(window) < 4:
                    window.append(pool.submit(_fetch_bytes, rest[next_idx], self._headers))
                    next_idx += 1
                chunk = window.popleft().result()
                self._append(fh, chunk)

    def _download_http(self, fh) -> None:
        with requests.get(self._url, headers=self._headers, stream=True, timeout=(5, 15)) as resp:
            if resp.status_code != 200:
                raise ProviderError(f"Источник вернул HTTP {resp.status_code}")
            for block in resp.iter_content(64 * 1024):
                if block:
                    self._append(fh, block)
        if self.written > 0:
            self._ready.set()

    def _run(self) -> None:
        try:
            if shutil.disk_usage(self.root).free < 150 * 1024**2:
                raise ProviderError("Недостаточно места на диске")
            with self.temp_path.open("wb") as fh:
                if self._protocol in _HLS_PROTOCOLS:
                    self._download_hls(fh)
                else:
                    self._download_http(fh)
            if self.written <= 0:
                raise ProviderError("Источник не отдал аудио")
            digest = _hash_file(self.temp_path)
            info = {"duration": self.duration}
            if self.album:
                info["album"] = self.album
            staged = StagedAudio(self.temp_path, f"files/{digest}{self.ext}", info, self.cover_url)
            self._on_complete(self, staged)
            with self._cond:
                self.done = True
                self._ready.set()
                self._cond.notify_all()
        except Exception as exc:
            reason = str(exc) if isinstance(exc, ProviderError) else "Ошибка потоковой загрузки"
            log.warning("Stream failed for track %s: %s (%s)", self.tid, reason, type(exc).__name__)
            with self._cond:
                self.failed = reason
                self._ready.set()
                self._cond.notify_all()
            self.temp_path.unlink(missing_ok=True)
        finally:
            self._on_finish(self)

    def iter_bytes(self, chunk_size: int = 65536) -> Iterator[bytes]:
        pos = 0
        with self.temp_path.open("rb") as fh:
            while True:
                with self._cond:
                    while pos >= self.written and not self.done and not self.failed:
                        self._cond.wait(timeout=1.0)
                    available = self.written
                    done = self.done
                    failed = self.failed
                if pos < available:
                    fh.seek(pos)
                    data = fh.read(min(chunk_size, available - pos))
                    if data:
                        pos += len(data)
                        yield data
                        continue
                if failed or (done and pos >= available):
                    break


class StreamRegistry:
    """Thread-safe registry of currently streaming tracks."""

    def __init__(self):
        self._lock = threading.Lock()
        self._active: dict[int, ActiveStream] = {}

    def get(self, tid: int) -> ActiveStream | None:
        with self._lock:
            return self._active.get(tid)

    def is_streaming(self, tid: int) -> bool:
        with self._lock:
            return tid in self._active

    def register(self, tid: int, stream: ActiveStream) -> None:
        with self._lock:
            self._active[tid] = stream

    def unregister(self, tid: int, stream: ActiveStream) -> None:
        with self._lock:
            if self._active.get(tid) is stream:
                self._active.pop(tid, None)


streams = StreamRegistry()
