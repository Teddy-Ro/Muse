"""A recording can have a local copy, a downloadable media asset, a stream, or a video link."""

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Protocol

from engine import norm

VERSION_ALIASES = {
    "ремикс": "remix",
    "лайв": "live",
    "акустика": "acoustic",
    "акустическая": "acoustic",
    "акустический": "acoustic",
    "кавер": "cover",
    "инструментал": "instrumental",
    "инструментальная": "instrumental",
    "инструментальный": "instrumental",
    "концерт": "concert",
    "концертная": "concert",
    "концертный": "concert",
    "демо": "demo",
    "мэшап": "mashup",
    "замедленная": "slowed",
    "замедленный": "slowed",
    "ускоренная": "sped",
    "ускоренный": "sped",
    "караоке": "karaoke",
}

VERSION_QUALIFIERS = frozenset(
    {
        "live",
        "remix",
        "cover",
        "acoustic",
        "karaoke",
        "instrumental",
        "slowed",
        "reverb",
        "sped",
        "nightcore",
        "8d",
        "concert",
        "unplugged",
        "demo",
        "tribute",
        "mashup",
        *VERSION_ALIASES,
    }
)

_NOISE_PATTERNS = (
    re.compile(r"\s*[\(\[]\s*official\s+(?:music\s+)?(?:video|audio|lyric(?:s)?|visualizer)\s*[\)\]]", re.I),
    re.compile(r"\s*[\(\[]\s*(?:lyrics?|audio|hd|hq|4k|explicit|clean|remaster(?:ed)?(?:\s+\d{4})?)\s*[\)\]]", re.I),
    re.compile(r"\s*-\s*topic\s*$", re.I),
)
_ARTIST_SPLIT_RE = re.compile(r"\s*(?:,|&|;|/|\bfeat\.?|\bft\.?|\bfeaturing\b|\bx\b)\s*", re.I)
_TITLE_SPLIT_RE = re.compile(r'^\s*([^—–\-"\u00ab]+?)\s*(?:[—–\-]+\s+|["\u00ab])(.+?)["\u00bb]?\s*$')
_WORD_RE = re.compile(r"[^\W_]+", re.UNICODE)


@dataclass(frozen=True)
class Recording:
    artist: str
    title: str
    duration: int = 0
    album: str = ""
    cover_url: str = ""


@dataclass(frozen=True)
class Video:
    video_id: str


@dataclass(frozen=True)
class Stream:
    url: str
    share: str


@dataclass(frozen=True)
class Download:
    url: str
    suffix: str
    params: dict = field(default_factory=dict, repr=False)


@dataclass(frozen=True)
class YtDlpAsset:
    url: str
    cover_url: str = ""


Asset = Download | YtDlpAsset | Stream | Video


@dataclass(frozen=True)
class Hit:
    song: Recording
    ref: str
    asset: Asset


class Provider(Protocol):
    name: str

    def search(self, query: str) -> Iterable[Hit]: ...

    def query(self, song: Recording) -> str: ...


def same_length(left, right, tolerance: int = 5) -> bool:
    return not left or not right or abs(left - right) <= tolerance


def _strip_noise(text: str) -> str:
    cleaned = text
    for pattern in _NOISE_PATTERNS:
        cleaned = pattern.sub("", cleaned)
    return cleaned.strip().strip('"\u00ab\u00bb').strip()


def _tokens(text: str) -> set[str]:
    return {tok for tok in _WORD_RE.findall(norm(text)) if tok}


def _version_tokens(text: str) -> set[str]:
    return {VERSION_ALIASES.get(tok, tok) for tok in _tokens(text) if tok in VERSION_QUALIFIERS}


def _compatible_version(wanted_title: str, candidate_title: str) -> bool:
    return _version_tokens(wanted_title) == _version_tokens(candidate_title)


def _split_artist_title(title: str) -> tuple[str, str] | None:
    match = _TITLE_SPLIT_RE.match(title)
    if not match:
        return None
    left, right = match.group(1).strip(), match.group(2).strip()
    if not left or not right:
        return None
    return left, right


def _similarity(left: str, right: str) -> float:
    a, b = norm(_strip_noise(left)), norm(_strip_noise(right))
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    seq = SequenceMatcher(None, a, b).ratio()
    ta = {VERSION_ALIASES.get(t, t) for t in _tokens(a)}
    tb = {VERSION_ALIASES.get(t, t) for t in _tokens(b)}
    jaccard = len(ta & tb) / len(ta | tb) if ta and tb else 0.0
    return max(seq, jaccard)


def _artist_parts(artist: str) -> list[str]:
    return [norm(_strip_noise(part)) for part in _ARTIST_SPLIT_RE.split(artist) if part.strip()]


def _artist_score(wanted_artist: str, candidate_artist: str, candidate_title: str) -> float:
    w_norm = norm(_strip_noise(wanted_artist))
    c_norm = norm(_strip_noise(candidate_artist))
    if not w_norm:
        return 0.0
    if w_norm == c_norm:
        return 1.0
    w_parts = set(_artist_parts(wanted_artist))
    c_parts = set(_artist_parts(candidate_artist))
    if w_parts and c_parts and (w_parts <= c_parts or w_parts & c_parts):
        if w_parts <= c_parts:
            return 0.9
    split = _split_artist_title(candidate_title)
    if split:
        embedded_artist = split[0]
        if norm(_strip_noise(embedded_artist)) == w_norm:
            return 0.85
        if _similarity(wanted_artist, embedded_artist) >= 0.9:
            return 0.82
    return _similarity(wanted_artist, candidate_artist)


def _title_score(wanted_title: str, candidate_title: str, wanted_artist: str) -> float:
    best = _similarity(wanted_title, candidate_title)
    split = _split_artist_title(candidate_title)
    if split:
        embedded_artist, embedded_title = split
        if _similarity(wanted_artist, embedded_artist) >= 0.78:
            best = max(best, _similarity(wanted_title, embedded_title))
    return best


def _exact_rank_key(hit: Hit) -> tuple[int, int, int]:
    full_length = int(hit.song.duration > 45)
    return (full_length, int(bool(hit.song.album)), int(bool(hit.song.cover_url)))


def _choose_fuzzy(song: Recording, candidates: list[Hit]) -> Hit | None:
    best_hit: Hit | None = None
    best_score = 0.0
    for hit in candidates:
        if not _compatible_version(song.title, hit.song.title):
            continue
        if not same_length(song.duration, hit.song.duration, tolerance=10):
            continue
        a_score = _artist_score(song.artist, hit.song.artist, hit.song.title)
        t_score = _title_score(song.title, hit.song.title, song.artist)
        total = 0.45 * a_score + 0.55 * t_score
        if a_score >= 0.75 and t_score >= 0.80 and total >= 0.80:
            preview_penalty = 0.15 if (not song.duration and 28 <= hit.song.duration <= 32) else 0.0
            rank_score = total - preview_penalty
            if rank_score > best_score:
                best_score = rank_score
                best_hit = hit
    return best_hit


def rank_candidates(song: Recording, results: Iterable[Hit], *, limit: int = 5) -> list[Hit]:
    """Return deduplicated matching hits ordered best-first for multi-candidate fallback."""
    items = list(results)
    exact: dict[str, Hit] = {}
    for h in items:
        if (
            norm(h.song.title) == norm(song.title)
            and norm(h.song.artist) == norm(song.artist)
            and same_length(song.duration, h.song.duration)
        ):
            exact.setdefault(h.ref, h)

    def _exact_sort_key(h: Hit) -> tuple[int, int, int, int]:
        album_match = int(bool(song.album and norm(song.album) == norm(h.song.album)))
        return (album_match, *_exact_rank_key(h))

    ordered: list[Hit] = sorted(exact.values(), key=_exact_sort_key, reverse=True)
    seen = {h.ref for h in ordered}

    fuzzy_scored: list[tuple[float, Hit]] = []
    for hit in items:
        if hit.ref in seen:
            continue
        if not _compatible_version(song.title, hit.song.title):
            continue
        if not same_length(song.duration, hit.song.duration, tolerance=10):
            continue
        a_score = _artist_score(song.artist, hit.song.artist, hit.song.title)
        t_score = _title_score(song.title, hit.song.title, song.artist)
        total = 0.45 * a_score + 0.55 * t_score
        if a_score >= 0.75 and t_score >= 0.80 and total >= 0.80:
            preview_penalty = 0.15 if (not song.duration and 28 <= hit.song.duration <= 32) else 0.0
            fuzzy_scored.append((total - preview_penalty, hit))
            seen.add(hit.ref)

    fuzzy_scored.sort(key=lambda pair: pair[0], reverse=True)
    ordered.extend(hit for _, hit in fuzzy_scored)
    return ordered[:limit]


def choose(song: Recording, results: Iterable[Hit], ref: str = "", *, pick_best: bool = False) -> Hit | None:
    """Match a recording. Strict exact match by default; fuzzy/tie-break only when pick_best=True."""
    items = list(results)
    if ref and pick_best:
        return next((h for h in items if h.ref == ref), None)

    matches = {
        h.ref: h
        for h in items
        if (not ref or h.ref == ref)
        and norm(h.song.title) == norm(song.title)
        and norm(h.song.artist) == norm(song.artist)
        and same_length(song.duration, h.song.duration)
    }
    if len(matches) > 1 and song.album:
        narrowed = {k: h for k, h in matches.items() if norm(song.album) == norm(h.song.album)}
        if narrowed or not pick_best:
            matches = narrowed
    if len(matches) == 1:
        return next(iter(matches.values()))
    if len(matches) > 1:
        return max(matches.values(), key=_exact_rank_key) if pick_best else None
    if pick_best and not ref:
        return _choose_fuzzy(song, items)
    return None
