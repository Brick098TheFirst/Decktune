"""Authoritative game-soundtrack discovery and ordering for DeckTune.

The important rule in this module is that a YouTube *search result* is never an
album.  Search results are relevance-ranked videos and therefore cannot prove
completeness or track order.  We instead discover album/playlist containers,
extract every entry, and retain their playlist indices.  MusicBrainz is used as
an independent track-list reference when it has a matching official digital
release.  Only the final, explicitly-labelled fallback estimates order from
numbers in individual video titles.

This module intentionally uses only Python's standard library.  Decky plugins
run on an appliance-like OS where installing Python dependencies is undesirable.
"""

from __future__ import annotations

import copy
import difflib
import hashlib
import json
import os
import re
import threading
import time
import unicodedata
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple
from urllib.parse import parse_qs, quote, urlencode, urlparse
from urllib.request import Request, urlopen


RunYtDlp = Callable[[Sequence[str], int], Tuple[int, str]]
MakeTrack = Callable[[Dict[str, Any]], Dict[str, Any]]
Log = Callable[[str], None]
HttpJson = Callable[[str], Dict[str, Any]]


_SOUNDTRACK_WORDS = {
    "ost",
    "original",
    "official",
    "game",
    "video",
    "soundtrack",
    "soundtracks",
    "score",
    "album",
    "music",
    "complete",
    "full",
}

_BAD_EDITION_WORDS = (
    "remix",
    "remixed",
    "reimagined",
    "cover",
    "covers",
    "tribute",
    "piano",
    "orchestral",
    "symphonic",
    "lofi",
    "lo-fi",
    "metal",
    "karaoke",
    "8-bit",
    "8 bit",
    "extended",
    "slowed",
    "reverb",
    "ambience",
    "ambient",
    "medley",
    "arrangement",
    "fanmade",
    "fan-made",
    "fan made",
    "live",
)

_UNAVAILABLE_TITLES = {
    "[deleted video]",
    "[private video]",
    "deleted video",
    "private video",
    "unavailable video",
}


def _collapse_space(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def normalize_text(value: Any) -> str:
    """Unicode-aware comparison form used for titles and cache keys."""
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.casefold().replace("&", " and ")
    text = re.sub(r"[™®©]", "", text)
    text = re.sub(r"[^\w]+", " ", text, flags=re.UNICODE)
    return _collapse_space(text)


def canonical_game_name(raw: str) -> str:
    """Turn a Steam/process label into a search-safe game title.

    Sequel numbers and subtitles are deliberately retained.  Only executable
    syntax and generic store/edition suffixes are removed.
    """
    name = str(raw or "").strip().strip("\"'")
    looks_like_path = (
        "\\" in name
        or name.startswith("/")
        or bool(re.match(r"^[A-Za-z]:[/\\\\]", name))
        or bool(re.search(r"/(?:[^/]+\.(?:exe|x86_64|appimage|bin|sh|bat|cmd))$", name, flags=re.I))
    )
    if looks_like_path:
        name = name.replace("\\", "/").rsplit("/", 1)[-1]
    name = re.sub(r"\.(?:exe|x86_64|appimage|bin|sh|bat|cmd)$", "", name, flags=re.I)
    name = re.sub(r"[™®©]", "", name)
    name = re.sub(r"\s*\((?:64|32)[ -]?bit\)\s*$", "", name, flags=re.I)
    name = re.sub(r"\s*[-–—:]\s*(?:steam|proton|wine)\s*$", "", name, flags=re.I)
    name = re.sub(
        r"\s*(?:[-–—:]|\(|\[)\s*(?:digital\s+)?(?:deluxe|ultimate|collector'?s?|complete|"
        r"game\s+of\s+the\s+year|goty)\s+edition\s*[\)\]]?\s*$",
        "",
        name,
        flags=re.I,
    )
    name = _collapse_space(name.replace("_", " "))
    return name or str(raw or "").strip()


def _title_without_noise(title: str, game_name: str = "") -> str:
    value = unicodedata.normalize("NFKC", str(title or ""))
    # Common uploader prefixes and explicit disc/track labels.
    value = re.sub(r"^\s*\[(?:official|ost|soundtrack|audio)[^\]]*\]\s*", "", value, flags=re.I)
    value = re.sub(r"^\s*(?:disc|disk|cd)\s*\d+\s*[-:|.]\s*", "", value, flags=re.I)
    value = re.sub(r"^\s*(?:track\s*)?#?\s*\d{1,4}\s*[-:|.)]\s*", "", value, flags=re.I)
    if game_name:
        # Escape literally: game titles frequently contain regex punctuation.
        value = re.sub(re.escape(game_name), " ", value, flags=re.I)
    value = re.sub(
        r"\b(?:original\s+(?:game\s+)?soundtrack|official\s+soundtrack|soundtrack|ost)\b",
        " ",
        value,
        flags=re.I,
    )
    return normalize_text(value)


def extract_track_position(title: str, game_name: str = "") -> Optional[Tuple[int, int]]:
    """Extract ``(disc, track)`` without treating years/game sequel numbers as tracks."""
    raw = unicodedata.normalize("NFKC", str(title or ""))
    if game_name:
        raw = re.sub(re.escape(game_name), " ", raw, flags=re.I)

    patterns = (
        # "Disc 2 Track 07", "CD2 - 07"
        r"\b(?:disc|disk|cd)\s*0*(\d{1,2})\D{0,12}(?:track\s*)?#?0*(\d{1,3})\b",
        # "2-07 Title" / "2.07 Title" (disc.track)
        r"^\s*[\[(]?0*(\d{1,2})\s*[-.]\s*0*(\d{1,3})(?:\s|[-:.)\]])",
    )
    for pattern in patterns:
        match = re.search(pattern, raw, flags=re.I)
        if match:
            disc, track = int(match.group(1)), int(match.group(2))
            if disc > 0 and track > 0:
                return disc, track

    # Strip game/album phrases before looking for a single leading number.  We
    # intentionally do not accept arbitrary embedded numbers (years, game IDs,
    # "Persona 5", etc.).
    raw = re.sub(
        r"^\s*\[(?:official|ost|soundtrack|audio)[^\]]*\]\s*",
        "",
        raw,
        flags=re.I,
    )
    raw = re.sub(
        r"^\s*(?:(?:official|original)\s+)*(?:video\s+game\s+)?(?:soundtrack|ost)\s*",
        "",
        raw,
        flags=re.I,
    )
    raw = re.sub(r"^\s*[-:|–—]+\s*", "", raw)
    match = re.search(
        r"^\s*(?:track\s*)?[#№]?[\[(]?0*(\d{1,4})(?:[\]).]|\s*[-:|]\s+|\s{2,})",
        raw,
        flags=re.I,
    )
    if match:
        number = int(match.group(1))
        # Four-digit values are overwhelmingly years, not soundtrack positions.
        if 0 < number < 1000:
            return 1, number
    return None


def fallback_track_sort_key(track: Dict[str, Any], game_name: str = "") -> Tuple[Any, ...]:
    """Deterministic natural ordering used only when no container/reference exists."""
    title = str(track.get("title") or "")
    position = extract_track_position(title, game_name)
    if position:
        return (0, position[0], position[1], normalize_text(title))
    natural = tuple(
        int(piece) if piece.isdigit() else piece
        for piece in re.split(r"(\d+)", normalize_text(title))
    )
    return (1, 9999, 9999, natural)


def parse_json_documents(text: str) -> List[Any]:
    """Parse JSON values from yt-dlp stdout even when stderr was appended.

    ``_run_ytdlp`` captures stdout and stderr together for diagnostics.  Using
    ``json.loads(text[text.find('{'):])`` breaks as soon as yt-dlp emits a line
    after the JSON.  ``raw_decode`` lets us recover each complete document.
    """
    decoder = json.JSONDecoder()
    values: List[Any] = []
    cursor = 0
    while cursor < len(text or ""):
        brace = min(
            (idx for idx in (text.find("{", cursor), text.find("[", cursor)) if idx >= 0),
            default=-1,
        )
        if brace < 0:
            break
        try:
            value, end = decoder.raw_decode(text, brace)
        except json.JSONDecodeError:
            cursor = brace + 1
            continue
        values.append(value)
        cursor = max(end, brace + 1)
    return values


def _contains_phrase(text: Any, phrase: str) -> bool:
    """Token-boundary phrase match (``live`` must not match ``Deliverance``)."""
    haystack = f" {normalize_text(text)} "
    needle = normalize_text(phrase)
    return bool(needle) and f" {needle} " in haystack


def _token_coverage(game_name: str, title: str) -> float:
    game_tokens = [t for t in normalize_text(game_name).split() if len(t) > 1]
    if not game_tokens:
        return 0.0
    title_tokens = set(normalize_text(title).split())
    return sum(token in title_tokens for token in game_tokens) / len(game_tokens)


def score_collection(
    game_name: str,
    title: str,
    url: str = "",
    uploader: str = "",
    track_count: int = 0,
    expected_count: int = 0,
) -> float:
    """Score an album/playlist candidate, strongly preferring official albums."""
    norm_title = normalize_text(title)
    norm_game = normalize_text(game_name)
    title_tokens = set(norm_title.split())
    coverage = _token_coverage(game_name, title)
    stripped_tokens = [t for t in norm_title.split() if t not in _SOUNDTRACK_WORDS]
    stripped = " ".join(stripped_tokens)
    similarity = difflib.SequenceMatcher(None, norm_game, stripped or norm_title).ratio()

    score = coverage * 70.0 + similarity * 25.0
    if "original game soundtrack" in norm_title:
        score += 28
    elif "original soundtrack" in norm_title:
        score += 24
    elif "official soundtrack" in norm_title:
        score += 20
    elif "soundtrack" in title_tokens or "ost" in title_tokens:
        score += 14

    parsed = urlparse(url or "")
    query = parse_qs(parsed.query)
    playlist_id = (query.get("list") or [""])[0]
    if playlist_id.startswith("OLAK5uy_") or "/browse/MPRE" in url:
        score += 42  # YouTube Music auto-generated album
    if "music.youtube.com" in parsed.netloc:
        score += 8
    if "topic" in normalize_text(uploader):
        score += 8
    if track_count > 1:
        score += min(12.0, 3.0 + track_count / 20.0)
    else:
        score -= 35

    lower = str(title or "")
    for marker in _BAD_EDITION_WORDS:
        if _contains_phrase(lower, marker) and not _contains_phrase(game_name, marker):
            score -= 24
    # DLC/bonus albums are valid only when that qualifier is part of the game
    # name.  This stops Celeste B-Sides/Farewell from replacing the base OST.
    for marker in ("b-sides", "b sides", "bonus", "dlc", "expansion"):
        if _contains_phrase(lower, marker) and not _contains_phrase(game_name, marker):
            score -= 18

    if expected_count > 0 and track_count > 0:
        ratio = min(track_count, expected_count) / max(track_count, expected_count)
        score += ratio * 35
        if track_count == expected_count:
            score += 18
        elif track_count < expected_count:
            score -= min(30, (expected_count - track_count) / expected_count * 40)
        elif track_count > expected_count * 1.35:
            score -= 12
    return score


def _candidate_url(entry: Dict[str, Any]) -> str:
    """Return a stable album/playlist URL from a flat search entry."""
    for key in ("webpage_url", "original_url", "url"):
        value = entry.get(key)
        if not isinstance(value, str) or not value:
            continue
        if value.startswith("http://") or value.startswith("https://"):
            parsed = urlparse(value)
            playlist_id = (parse_qs(parsed.query).get("list") or [""])[0]
            if playlist_id:
                return f"https://www.youtube.com/playlist?list={quote(playlist_id)}"
            return value
    playlist_id = str(entry.get("playlist_id") or "")
    if playlist_id and playlist_id not in {"NA", "None"}:
        return f"https://www.youtube.com/playlist?list={quote(playlist_id)}"
    item_id = str(entry.get("id") or "")
    if item_id.startswith(("PL", "OLAK5uy_", "UU", "RD")):
        return f"https://www.youtube.com/playlist?list={quote(item_id)}"
    if item_id.startswith("MPRE"):
        return f"https://music.youtube.com/browse/{quote(item_id)}"
    return ""


def _artist_credit(credits: Any) -> str:
    if not isinstance(credits, list):
        return ""
    parts: List[str] = []
    for credit in credits:
        if not isinstance(credit, dict):
            continue
        name = credit.get("name") or (credit.get("artist") or {}).get("name")
        if name:
            parts.append(str(name) + str(credit.get("joinphrase") or ""))
    return "".join(parts).strip()


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


class SoundtrackResolver:
    """Discover, validate, cache, and return a complete ordered soundtrack."""

    CACHE_VERSION = 3
    SUCCESS_TTL = 7 * 24 * 60 * 60
    EMPTY_TTL = 15 * 60
    _mb_lock = threading.Lock()
    _mb_last_request = 0.0

    def __init__(
        self,
        run_ytdlp: RunYtDlp,
        make_track: MakeTrack,
        cache_file: str = "",
        logger: Optional[Log] = None,
        http_json: Optional[HttpJson] = None,
    ):
        self._run_ytdlp = run_ytdlp
        self._make_track = make_track
        self._cache_file = cache_file
        self._log = logger or (lambda _line: None)
        self._http_json_override = http_json
        self._cache_lock = threading.RLock()
        self._resolve_locks: Dict[str, threading.Lock] = {}
        self._cache = self._load_cache()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def resolve(self, game_name: str, limit: int = 0, force_refresh: bool = False) -> Dict[str, Any]:
        game = canonical_game_name(game_name)
        key = normalize_text(game)
        if not key:
            return self._empty_result(game_name, "A game name is required.")

        with self._cache_lock:
            lock = self._resolve_locks.setdefault(key, threading.Lock())
        with lock:
            previous = self._cached_result(key)
            if previous is not None and not force_refresh:
                return self._limited(previous, limit, cached=True)

            started = time.monotonic()
            used_previous = False
            reference = self._musicbrainz_reference(game)
            candidates = self._discover_collections(game)
            if reference:
                for relation_url in reference.get("urls", []):
                    candidates.append({
                        "title": reference.get("album", game),
                        "url": relation_url,
                        "uploader": reference.get("artist", ""),
                        "relation": True,
                    })

            result = self._resolve_candidates(game, candidates, reference)
            if not result.get("tracks") and reference and reference.get("tracks"):
                result = self._resolve_reference_one_by_one(game, reference)
            if not result.get("tracks"):
                result = self._numbered_search_fallback(game)
            if not result.get("tracks") and previous and previous.get("tracks"):
                result = previous
                used_previous = True
                result["message"] = (
                    "Refresh could not reach a soundtrack source; showing the last verified cached result."
                )

            result["game"] = game
            result["resolved_at"] = int(time.time())
            result["resolution_seconds"] = round(time.monotonic() - started, 2)
            self._store_result(key, result)
            return self._limited(result, limit, cached=used_previous)

    # ------------------------------------------------------------------
    # Cache
    # ------------------------------------------------------------------
    def _load_cache(self) -> Dict[str, Any]:
        if not self._cache_file:
            return {"version": self.CACHE_VERSION, "entries": {}}
        try:
            with open(self._cache_file, "r", encoding="utf-8") as handle:
                value = json.load(handle)
            if value.get("version") == self.CACHE_VERSION and isinstance(value.get("entries"), dict):
                return value
        except Exception:
            pass
        return {"version": self.CACHE_VERSION, "entries": {}}

    def _cached_result(self, key: str) -> Optional[Dict[str, Any]]:
        with self._cache_lock:
            item = (self._cache.get("entries") or {}).get(key)
            if not isinstance(item, dict) or not isinstance(item.get("result"), dict):
                return None
            result = item["result"]
            ttl = self.SUCCESS_TTL if result.get("tracks") else self.EMPTY_TTL
            if time.time() - float(item.get("saved_at") or 0) > ttl:
                return None
            return copy.deepcopy(result)

    def _store_result(self, key: str, result: Dict[str, Any]) -> None:
        with self._cache_lock:
            entries = self._cache.setdefault("entries", {})
            entries[key] = {"saved_at": time.time(), "result": copy.deepcopy(result)}
            # Bound metadata storage without ever truncating an individual OST.
            if len(entries) > 40:
                oldest = sorted(entries, key=lambda k: float(entries[k].get("saved_at") or 0))
                for stale in oldest[:-40]:
                    entries.pop(stale, None)
            if not self._cache_file:
                return
            try:
                os.makedirs(os.path.dirname(self._cache_file), exist_ok=True)
                temp = self._cache_file + ".tmp"
                with open(temp, "w", encoding="utf-8") as handle:
                    json.dump(self._cache, handle, ensure_ascii=False, separators=(",", ":"))
                os.replace(temp, self._cache_file)
            except Exception as exc:
                self._log(f"[ost-cache] write failed: {exc}")

    @staticmethod
    def _limited(result: Dict[str, Any], limit: int, cached: bool) -> Dict[str, Any]:
        value = copy.deepcopy(result)
        value["cached"] = cached
        requested = _safe_int(limit)
        if requested > 0:
            value["tracks"] = value.get("tracks", [])[:requested]
            value["truncated"] = len(result.get("tracks", [])) > requested
        else:
            value["truncated"] = False
        value["returned_tracks"] = len(value.get("tracks", []))
        return value

    # ------------------------------------------------------------------
    # MusicBrainz reference metadata
    # ------------------------------------------------------------------
    def _http_json(self, url: str) -> Dict[str, Any]:
        if self._http_json_override:
            return self._http_json_override(url)
        request = Request(
            url,
            headers={
                "Accept": "application/json",
                "User-Agent": "DeckTune/0.3 (https://github.com/Brick098TheFirst/Decktune)",
            },
        )
        # MusicBrainz requires clients to average no more than one request/sec.
        with self._mb_lock:
            wait = 1.05 - (time.monotonic() - self._mb_last_request)
            if wait > 0:
                time.sleep(wait)
            with urlopen(request, timeout=12) as response:
                payload = json.load(response)
            type(self)._mb_last_request = time.monotonic()
        return payload

    @staticmethod
    def _release_score(game: str, release: Dict[str, Any]) -> float:
        title = str(release.get("title") or "")
        group = release.get("release-group") or {}
        secondary = {normalize_text(v) for v in group.get("secondary-types") or []}
        primary = normalize_text(group.get("primary-type") or "")
        score = float(release.get("score") or 0) * 0.2
        score += _token_coverage(game, title) * 60
        stripped = " ".join(t for t in normalize_text(title).split() if t not in _SOUNDTRACK_WORDS)
        score += difflib.SequenceMatcher(None, normalize_text(game), stripped).ratio() * 30
        if "soundtrack" in secondary:
            score += 65
        if primary == "album":
            score += 12
        if release.get("status") == "Official":
            score += 10
        text_rep = release.get("text-representation") or {}
        if text_rep.get("language") in (None, "", "eng"):
            score += 8
        if release.get("country") == "XW":
            score += 4
        disambiguation = normalize_text(release.get("disambiguation") or "")
        if any(word in disambiguation for word in ("bandcamp", "steam", "streaming")):
            score += 8
        count = _safe_int(release.get("track-count"))
        if count > 1:
            score += min(15, count / 10)
        if any(
            _contains_phrase(title + " " + " ".join(secondary), bad)
            and not _contains_phrase(game, bad)
            for bad in _BAD_EDITION_WORDS
        ):
            score -= 45
        return score

    def _musicbrainz_reference(self, game: str) -> Optional[Dict[str, Any]]:
        escaped = game.replace("\\", "\\\\").replace('"', '\\"')
        query = (
            f'(release:"{escaped} Original Soundtrack" OR release:"{escaped} Soundtrack") '
            'AND status:official AND format:"Digital Media"'
        )
        search_url = "https://musicbrainz.org/ws/2/release/?" + urlencode({
            "query": query,
            "fmt": "json",
            "limit": 20,
        })
        try:
            search = self._http_json(search_url)
            releases = [r for r in search.get("releases") or [] if isinstance(r, dict)]
            if not releases:
                return None
            release = max(releases, key=lambda r: self._release_score(game, r))
            if self._release_score(game, release) < 90:
                return None
            release_id = str(release.get("id") or "")
            if not release_id:
                return None
            lookup_url = (
                f"https://musicbrainz.org/ws/2/release/{quote(release_id)}?"
                "inc=recordings%2Bartist-credits%2Burl-rels&fmt=json"
            )
            details = self._http_json(lookup_url)
        except Exception as exc:
            self._log(f"[musicbrainz] {game}: {type(exc).__name__}: {exc}")
            return None

        tracks: List[Dict[str, Any]] = []
        media = sorted(
            (m for m in details.get("media") or [] if isinstance(m, dict)),
            key=lambda m: _safe_int(m.get("position"), 9999),
        )
        for disc_fallback, medium in enumerate(media, 1):
            disc = _safe_int(medium.get("position"), disc_fallback)
            medium_tracks = sorted(
                (t for t in medium.get("tracks") or [] if isinstance(t, dict)),
                key=lambda t: _safe_int(t.get("position"), 999999),
            )
            for fallback, item in enumerate(medium_tracks, 1):
                recording = item.get("recording") or {}
                tracks.append({
                    "title": item.get("title") or recording.get("title") or "Unknown",
                    "artist": _artist_credit(item.get("artist-credit"))
                    or _artist_credit(recording.get("artist-credit")),
                    "duration": (_safe_int(item.get("length") or recording.get("length")) / 1000),
                    "disc_number": disc,
                    "track_number": _safe_int(item.get("position"), fallback),
                    "medium_title": medium.get("title") or "",
                })

        urls: List[str] = []
        for relation in details.get("relations") or []:
            resource = ((relation or {}).get("url") or {}).get("resource")
            if not isinstance(resource, str):
                continue
            host = urlparse(resource).netloc.casefold()
            if any(site in host for site in ("youtube.com", "youtu.be", "bandcamp.com", "soundcloud.com")):
                urls.append(resource)

        result = {
            "album": details.get("title") or release.get("title") or f"{game} Soundtrack",
            "artist": _artist_credit(details.get("artist-credit"))
            or _artist_credit(release.get("artist-credit")),
            "release_id": release_id,
            "release_date": details.get("date") or release.get("date") or "",
            "tracks": tracks,
            "urls": list(dict.fromkeys(urls)),
        }
        self._log(f"[musicbrainz] {game}: {result['album']} ({len(tracks)} tracks)")
        return result

    # ------------------------------------------------------------------
    # Container discovery/extraction
    # ------------------------------------------------------------------
    def _discover_collections(self, game: str) -> List[Dict[str, Any]]:
        encoded = quote(f"{game} original soundtrack")
        # yt-dlp explicitly supports YouTube Music section fragments such as
        # #albums.  Normal YouTube's `sp` token below filters to playlists only.
        search_urls = (
            f"https://music.youtube.com/search?q={encoded}#albums",
            f"https://www.youtube.com/results?search_query={encoded}&sp=EgIQAw%253D%253D",
            f"https://www.youtube.com/results?search_query={quote(game + ' complete OST')}&sp=EgIQAw%253D%253D",
        )
        candidates: List[Dict[str, Any]] = []
        for search_url in search_urls:
            code, text = self._run_ytdlp((
                "--ignore-config",
                "--dump-single-json",
                "--flat-playlist",
                "--skip-download",
                "--no-warnings",
                "--playlist-end",
                "12",
                search_url,
            ), 150)
            docs = parse_json_documents(text)
            if code != 0 and not docs:
                continue
            for doc in docs:
                entries = doc.get("entries") if isinstance(doc, dict) else None
                for entry in entries or []:
                    if not isinstance(entry, dict):
                        continue
                    url = _candidate_url(entry)
                    if not url:
                        continue
                    candidates.append({
                        "title": entry.get("title") or "",
                        "url": url,
                        "uploader": entry.get("uploader") or entry.get("channel") or "",
                        "playlist_count": _safe_int(entry.get("playlist_count") or entry.get("n_entries")),
                    })

        # Dedupe aliases of the same playlist while retaining discovery rank.
        output: List[Dict[str, Any]] = []
        seen = set()
        for rank, candidate in enumerate(candidates):
            identity = self._url_identity(candidate.get("url", ""))
            if not identity or identity in seen:
                continue
            seen.add(identity)
            candidate["discovery_rank"] = rank
            output.append(candidate)
        return output

    @staticmethod
    def _url_identity(url: str) -> str:
        parsed = urlparse(url or "")
        query = parse_qs(parsed.query)
        playlist = (query.get("list") or [""])[0]
        if playlist:
            return "youtube:" + playlist
        return (parsed.netloc + parsed.path).casefold().rstrip("/")

    def _extract_collection(self, candidate: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        url = str(candidate.get("url") or "")
        if not url:
            return None
        code, text = self._run_ytdlp((
            "--ignore-config",
            "--dump-single-json",
            "--flat-playlist",
            "--skip-download",
            "--no-warnings",
            "--ignore-errors",
            "--yes-playlist",
            url,
        ), 240)
        docs = [d for d in parse_json_documents(text) if isinstance(d, dict)]
        if code != 0 and not docs:
            return None
        # Prefer the document with the most concrete entries.  Some extractors
        # emit a transparent wrapper followed by the actual album.
        docs_with_entries = [d for d in docs if isinstance(d.get("entries"), list)]
        if not docs_with_entries:
            return None
        data = max(docs_with_entries, key=lambda d: len(d.get("entries") or []))
        entries = data.get("entries") or []
        title = data.get("title") or data.get("playlist_title") or candidate.get("title") or ""
        uploader = (
            data.get("uploader")
            or data.get("channel")
            or data.get("playlist_uploader")
            or candidate.get("uploader")
            or ""
        )
        source_url = data.get("webpage_url") or data.get("original_url") or url
        expected = _safe_int(data.get("playlist_count") or data.get("n_entries")) or len(entries)
        available = sum(self._entry_available(e) for e in entries)
        return {
            "candidate": candidate,
            "data": data,
            "entries": entries,
            "title": str(title),
            "uploader": str(uploader),
            "url": str(source_url),
            "expected": expected,
            "available": available,
        }

    @staticmethod
    def _entry_available(entry: Any) -> bool:
        if not isinstance(entry, dict):
            return False
        raw_url = entry.get("webpage_url") or entry.get("original_url") or entry.get("url")
        if not entry.get("id") and not (isinstance(raw_url, str) and raw_url.startswith(("http://", "https://"))):
            return False
        if normalize_text(entry.get("title")) in {normalize_text(v) for v in _UNAVAILABLE_TITLES}:
            return False
        availability = normalize_text(entry.get("availability") or "")
        return availability not in {"private", "needs auth", "subscriber only", "premium only"}

    def _resolve_candidates(
        self,
        game: str,
        candidates: List[Dict[str, Any]],
        reference: Optional[Dict[str, Any]],
    ) -> Dict[str, Any]:
        expected_reference = len(reference.get("tracks") or []) if reference else 0
        # Rank cheap discovery metadata first, then only open the most plausible
        # containers.  MusicBrainz relations always get a chance.
        unique: Dict[str, Dict[str, Any]] = {}
        for candidate in candidates:
            identity = self._url_identity(str(candidate.get("url") or ""))
            if identity and identity not in unique:
                unique[identity] = candidate
        ranked = sorted(
            unique.values(),
            key=lambda c: score_collection(
                game,
                str(c.get("title") or ""),
                str(c.get("url") or ""),
                str(c.get("uploader") or ""),
                _safe_int(c.get("playlist_count")),
                expected_reference,
            ) + (35 if c.get("relation") else 0),
            reverse=True,
        )
        selected = ranked[:8]
        for relation in (c for c in ranked[8:] if c.get("relation")):
            selected.append(relation)

        extracted: List[Tuple[float, Dict[str, Any]]] = []
        for candidate in selected:
            collection = self._extract_collection(candidate)
            if not collection or collection["available"] < 2:
                continue
            score = score_collection(
                game,
                collection["title"],
                collection["url"],
                collection["uploader"],
                collection["available"],
                expected_reference,
            )
            if candidate.get("relation"):
                score += 45
            extracted.append((score, collection))

        if not extracted:
            return self._empty_result(game, "No soundtrack album or playlist could be opened.")
        extracted.sort(key=lambda item: item[0], reverse=True)
        best_score, best = extracted[0]
        if best_score < 55:
            return self._empty_result(game, "No sufficiently reliable soundtrack album was found.")

        tracks, unavailable = self._tracks_from_collection(best)
        source_kind = self._source_kind(best["url"])
        ordering = "album" if source_kind in {"youtube_music_album", "bandcamp_album"} else "playlist"
        matched_count = 0
        missing_reference: List[Dict[str, Any]] = []
        if reference and reference.get("tracks"):
            tracks, matched_count, missing_reference, did_reorder = self._align_to_reference(
                tracks,
                reference["tracks"],
                preserve_source_order=(source_kind == "youtube_music_album"),
            )
            if did_reorder:
                ordering = "musicbrainz"

            # Fill unavailable/missing album entries in authoritative reference
            # order.  This normally does no work for a healthy official album.
            if missing_reference:
                replacements = self._search_reference_tracks(game, missing_reference)
                if replacements:
                    tracks, matched_count, missing_reference, _ = self._align_to_reference(
                        tracks + replacements,
                        reference["tracks"],
                        preserve_source_order=False,
                    )
                    ordering = "musicbrainz"

        expected = len(reference.get("tracks") or []) if reference else best["expected"]
        if reference:
            missing_titles = [str(item.get("title") or "") for item in missing_reference]
            complete = not missing_reference and matched_count == expected
            verified_by = "musicbrainz" if complete else "musicbrainz_partial"
        else:
            missing_titles = []
            complete = not unavailable and len(tracks) == expected
            verified_by = "source_playlist" if complete else "source_playlist_partial"

        album = (reference or {}).get("album") or best["title"]
        result = {
            "tracks": tracks,
            "album": album,
            "artist": (reference or {}).get("artist") or best["uploader"],
            "source": source_kind,
            "source_url": best["url"],
            "ordering": ordering,
            "complete": bool(complete),
            "verified_by": verified_by,
            "expected_tracks": expected,
            "available_tracks": len(tracks),
            "missing_tracks": missing_titles,
            "unavailable_tracks": unavailable,
            "candidate_score": round(best_score, 2),
            "message": self._result_message(complete, len(tracks), expected, ordering),
        }
        self._log(
            f"[ost] {game}: {album!r}, source={source_kind}, "
            f"tracks={len(tracks)}/{expected}, order={ordering}, score={best_score:.1f}"
        )
        return result

    @staticmethod
    def _source_kind(url: str) -> str:
        parsed = urlparse(url or "")
        playlist = (parse_qs(parsed.query).get("list") or [""])[0]
        if playlist.startswith("OLAK5uy_") or "/browse/MPRE" in url:
            return "youtube_music_album"
        if "bandcamp.com" in parsed.netloc:
            return "bandcamp_album"
        if "soundcloud.com" in parsed.netloc:
            return "soundcloud_set"
        return "youtube_playlist"

    @staticmethod
    def _result_message(complete: bool, available: int, expected: int, ordering: str) -> str:
        if complete:
            label = "official album order" if ordering == "album" else f"{ordering} order"
            return f"Complete: {available} of {expected} tracks in {label}."
        if expected:
            return f"Found {available} of {expected} known tracks; unavailable tracks are listed below."
        return f"Found {available} tracks; completeness could not be independently verified."

    def _tracks_from_collection(self, collection: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[str]]:
        entries = list(collection.get("entries") or [])
        indexed: List[Tuple[int, int, Dict[str, Any]]] = []
        unavailable: List[str] = []
        for fallback, entry in enumerate(entries, 1):
            if not self._entry_available(entry):
                if isinstance(entry, dict):
                    unavailable.append(str(entry.get("title") or f"Track {fallback}"))
                else:
                    unavailable.append(f"Track {fallback}")
                continue
            position = _safe_int(entry.get("playlist_index"), fallback)
            indexed.append((position, fallback, entry))
        # Playlist index is the source of truth.  The fallback keeps duplicate or
        # absent indices stable rather than falling back to title sorting.
        indexed.sort(key=lambda item: (item[0], item[1]))

        tracks: List[Dict[str, Any]] = []
        for position, _fallback, entry in indexed:
            track = self._make_track(entry)
            if not isinstance(track, dict) or not track.get("id"):
                unavailable.append(str(entry.get("title") or f"Track {position}"))
                continue
            track["track_number"] = position
            track["disc_number"] = _safe_int(entry.get("disc_number"), 1)
            track["album"] = collection.get("title") or ""
            track["playlist_id"] = (
                entry.get("playlist_id")
                or collection.get("data", {}).get("id")
                or parse_qs(urlparse(collection.get("url") or "").query).get("list", [""])[0]
            )
            track["source"] = self._source_kind(collection.get("url") or "")
            tracks.append(track)
        return tracks, unavailable

    # ------------------------------------------------------------------
    # Independent reference alignment and missing-track resolution
    # ------------------------------------------------------------------
    @staticmethod
    def _track_match_score(track: Dict[str, Any], reference: Dict[str, Any]) -> float:
        left = _title_without_noise(str(track.get("canonical_title") or track.get("title") or ""))
        right = _title_without_noise(str(reference.get("title") or ""))
        if not left or not right:
            return 0.0
        if left == right:
            title_score = 1.0
        elif left in right or right in left:
            title_score = 0.9
        else:
            title_score = difflib.SequenceMatcher(None, left, right).ratio()
        a = float(track.get("duration") or 0)
        b = float(reference.get("duration") or 0)
        if a > 0 and b > 0:
            difference = abs(a - b)
            if difference <= 3:
                title_score += 0.08
            elif difference > max(20, b * 0.2):
                title_score -= 0.15
        return max(0.0, min(1.08, title_score))

    def _align_to_reference(
        self,
        tracks: List[Dict[str, Any]],
        reference: List[Dict[str, Any]],
        preserve_source_order: bool,
    ) -> Tuple[List[Dict[str, Any]], int, List[Dict[str, Any]], bool]:
        unused = set(range(len(tracks)))
        matches: List[Tuple[Dict[str, Any], Dict[str, Any], float]] = []
        missing: List[Dict[str, Any]] = []
        for ref in reference:
            best_index = -1
            best_score = 0.0
            for index in unused:
                score = self._track_match_score(tracks[index], ref)
                if score > best_score:
                    best_index, best_score = index, score
            if best_index >= 0 and best_score >= 0.68:
                unused.remove(best_index)
                matches.append((tracks[best_index], ref, best_score))
            else:
                missing.append(ref)

        ratio = len(matches) / len(reference) if reference else 0.0
        # A weak reference match is useful for completeness diagnostics but must
        # never scramble a good source playlist.
        can_apply = ratio >= 0.72 and len(matches) >= min(5, len(reference))
        if not can_apply:
            return tracks, len(matches), missing, False

        by_track_identity = {id(track): ref for track, ref, _score in matches}
        for track, ref, _score in matches:
            track["canonical_title"] = ref.get("title") or track.get("title")
            track["track_number"] = ref.get("track_number") or track.get("track_number")
            track["disc_number"] = ref.get("disc_number") or track.get("disc_number")
            if not track.get("uploader") and ref.get("artist"):
                track["uploader"] = ref["artist"]

        if preserve_source_order:
            # YouTube Music album order is already authoritative.  We enrich its
            # positions but do not let fuzzy matching move localized titles.
            return tracks, len(matches), missing, False

        ordered = [track for track, _ref, _score in matches]
        # Only retain unmatched source entries when the reference itself was not
        # complete enough to identify most of the source.  This prevents remixes
        # appended to fan playlists from masquerading as OST tracks.
        if ratio < 0.9:
            ordered.extend(tracks[index] for index in sorted(unused))
        changed = [id(t) for t in ordered] != [id(t) for t in tracks]
        return ordered, len(matches), missing, changed

    def _search_reference_tracks(
        self,
        game: str,
        references: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """Resolve missing official titles in bounded batches while retaining order."""
        found: List[Dict[str, Any]] = []
        # One yt-dlp process can accept multiple ytsearch URLs.  This avoids one
        # process startup per track while each result remains a separate JSON doc.
        for offset in range(0, len(references), 20):
            batch = references[offset : offset + 20]
            args: List[str] = [
                "--ignore-config",
                "--dump-single-json",
                "--flat-playlist",
                "--skip-download",
                "--no-warnings",
            ]
            for ref in batch:
                query = f'{game} soundtrack "{ref.get("title") or ""}"'
                args.append(f"ytsearch5:{query}")
            code, text = self._run_ytdlp(tuple(args), max(240, len(batch) * 25))
            docs = [d for d in parse_json_documents(text) if isinstance(d, dict)]
            if code != 0 and not docs:
                continue
            for ref, doc in zip(batch, docs):
                entries = [e for e in doc.get("entries") or [] if isinstance(e, dict)]
                best: Optional[Dict[str, Any]] = None
                best_score = 0.0
                for entry in entries:
                    track = self._make_track(entry)
                    score = self._track_match_score(track, ref)
                    lower = entry.get("title") or ""
                    if any(_contains_phrase(lower, marker) for marker in _BAD_EDITION_WORDS):
                        score -= 0.2
                    if score > best_score:
                        best, best_score = track, score
                if best and best_score >= 0.68:
                    best["youtube_title"] = best.get("title")
                    best["canonical_title"] = ref.get("title")
                    best["title"] = ref.get("title") or best.get("title")
                    best["track_number"] = ref.get("track_number")
                    best["disc_number"] = ref.get("disc_number")
                    best["source"] = "youtube_search_matched"
                    found.append(best)
        return found

    def _resolve_reference_one_by_one(self, game: str, reference: Dict[str, Any]) -> Dict[str, Any]:
        refs = reference.get("tracks") or []
        tracks = self._search_reference_tracks(game, refs)
        ordered, matched, missing, _ = self._align_to_reference(tracks, refs, preserve_source_order=False)
        complete = matched == len(refs) and not missing
        return {
            "tracks": ordered,
            "album": reference.get("album") or f"{game} Soundtrack",
            "artist": reference.get("artist") or "",
            "source": "youtube_track_matching",
            "source_url": "",
            "ordering": "musicbrainz",
            "complete": complete,
            "verified_by": "musicbrainz" if complete else "musicbrainz_partial",
            "expected_tracks": len(refs),
            "available_tracks": len(ordered),
            "missing_tracks": [str(item.get("title") or "") for item in missing],
            "unavailable_tracks": [],
            "message": self._result_message(complete, len(ordered), len(refs), "musicbrainz"),
        }

    # ------------------------------------------------------------------
    # Last-resort individual video search
    # ------------------------------------------------------------------
    def _numbered_search_fallback(self, game: str) -> Dict[str, Any]:
        query = f"{game} complete OST soundtrack track"
        code, text = self._run_ytdlp((
            "--ignore-config",
            "--dump-single-json",
            "--flat-playlist",
            "--skip-download",
            "--no-warnings",
            f"ytsearch200:{query}",
        ), 240)
        docs = [d for d in parse_json_documents(text) if isinstance(d, dict)]
        entries: List[Dict[str, Any]] = []
        for doc in docs:
            entries.extend(e for e in doc.get("entries") or [] if isinstance(e, dict))
        tracks: List[Dict[str, Any]] = []
        seen = set()
        for entry in entries:
            position = extract_track_position(str(entry.get("title") or ""), game)
            if not position:
                continue
            track = self._make_track(entry)
            identity = str(track.get("id") or track.get("webpage_url") or "")
            if not identity or identity in seen:
                continue
            seen.add(identity)
            track["disc_number"], track["track_number"] = position
            track["source"] = "youtube_search"
            tracks.append(track)
        tracks.sort(key=lambda track: fallback_track_sort_key(track, game))
        return {
            "tracks": tracks,
            "album": f"{game} Soundtrack",
            "artist": "",
            "source": "youtube_search_fallback",
            "source_url": "",
            "ordering": "track_number_estimate",
            "complete": False,
            "verified_by": "none",
            "expected_tracks": 0,
            "available_tracks": len(tracks),
            "missing_tracks": [],
            "unavailable_tracks": [],
            "message": (
                f"Found {len(tracks)} numbered uploads. Order is estimated because no album "
                "playlist or independent track list was available."
            ),
        }

    @staticmethod
    def _empty_result(game: str, message: str) -> Dict[str, Any]:
        return {
            "game": game,
            "tracks": [],
            "album": "",
            "artist": "",
            "source": "none",
            "source_url": "",
            "ordering": "none",
            "complete": False,
            "verified_by": "none",
            "expected_tracks": 0,
            "available_tracks": 0,
            "missing_tracks": [],
            "unavailable_tracks": [],
            "message": message,
        }


def stable_cache_key(url: str, fallback_id: str = "") -> str:
    """Filesystem-safe cache key for YouTube and non-YouTube sources."""
    candidate = str(fallback_id or "")
    if re.fullmatch(r"[A-Za-z0-9_-]{6,80}", candidate):
        return candidate
    return hashlib.sha256(str(url or candidate).encode("utf-8", errors="replace")).hexdigest()[:32]
