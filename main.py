"""
DeckTune - A full blown music player for the Steam Deck (Decky Loader plugin).

Backend responsibilities:
  * yt-dlp searching (tracks, artists, OSTs, recommendations)
  * downloading audio into a *temporary* scratch folder
  * a tiny local HTTP server that streams the temp/cached audio to the Deck UI
  * detecting the currently playing game (Steam + non-Steam / raw .exe via /proc)
  * persistence of playlists / favorites as JSON in the Decky settings dir
  * optional dependency management (install yt-dlp into py_modules, check ffmpeg)
"""

import os
import sys
import re
import io
import time
import json
import glob
import shutil
import socket
import tempfile
import threading
import mimetypes
import asyncio
import traceback
import hashlib
import urllib.request
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, unquote
from typing import Optional, Dict, Any, List

# Decky may load main.py through importlib while its process cwd is elsewhere.
# Ensure sibling backend modules from the packaged plugin are importable.
_MODULE_DIR = os.path.dirname(os.path.abspath(__file__))
if _MODULE_DIR not in sys.path:
    sys.path.insert(0, _MODULE_DIR)

from soundtrack import (
    SoundtrackResolver,
    fallback_track_sort_key,
    parse_json_documents,
    stable_cache_key,
)
from game_detection import (
    HELPER_MARKERS,
    clean_game_name,
    emulator_rom_name,
    emulator_window_name,
    normalize_steam_appid,
    process_candidate_score,
    process_is_skipped,
    shortcut_name_for_appid,
)

# --- decky loader injects the `decky` module; provide a graceful fallback so we
# can also sanity-check this file on a plain desktop with a tiny stub. ---------
try:
    import decky
except ImportError:  # pragma: no cover - only when not running under decky
    class _DECKY_STUB:
        def __init__(self):
            self.logger = _Logger()
            self.DECKY_USER_HOME = os.path.expanduser("~")
            self.DECKY_PLUGIN_DIR = os.path.dirname(os.path.abspath(__file__))
            shm_runtime = "/dev/shm" if (os.path.isdir("/dev/shm") and os.access("/dev/shm", os.W_OK)) else tempfile.gettempdir()
            self.DECKY_PLUGIN_RUNTIME_DIR = os.path.join(shm_runtime, "decktune-runtime")
            self.DECKY_PLUGIN_SETTINGS_DIR = os.path.join(self.DECKY_USER_HOME, ".config", "decktune")
            os.makedirs(self.DECKY_PLUGIN_RUNTIME_DIR, exist_ok=True)
            os.makedirs(self.DECKY_PLUGIN_SETTINGS_DIR, exist_ok=True)
    class _Logger:
        def info(self, *a): print("INFO:", *a)
        def warn(self, *a): print("WARN:", *a)
        def error(self, *a): print("ERROR:", *a)
        def debug(self, *a): print("DEBUG:", *a)
    decky = _DECKY_STUB()

PLUGIN_DIR = decky.DECKY_PLUGIN_DIR
# Standalone, self-contained yt-dlp binary (a PyInstaller executable that
# bundles its own Python interpreter and OpenSSL). Invoking yt-dlp as a
# *subprocess* (never an in-process import) means a yt-dlp hiccup can never take
# down the Decky plugin, and because it bundles its own Python/OpenSSL it's
# immune to the Deck's system Python being broken (e.g. the SteamOS 3.14 ssl /
# OpenSSL version mismatch).
BIN_DIR = os.path.join(PLUGIN_DIR, "bin")
# Two independent yt-dlp distributions are shipped:
#   * yt-dlp: a self-contained executable (works even when system Python/SSL is broken)
#   * yt-dlp-py: the official platform-independent zipapp (works on older glibc)
# The backend probes both and uses the first one that actually executes.
BIN_YTDLP = os.path.join(BIN_DIR, "yt-dlp")
BIN_YTDLP_PY = os.path.join(BIN_DIR, "yt-dlp-py")
BIN_QJS = os.path.join(BIN_DIR, "qjs")

# The audio cache lives in a *temporary* scratch folder by design so that
# a reboot / `decky clean` can reclaim space.  By default we prefer `/dev/shm`
# (shared memory RAMDisk, standard on Linux distros including SteamOS) when
# available and writable, so temporary audio downloads do not add write
# operations to SSD storage and are automatically wiped per reboot. If `/dev/shm`
# is unavailable or the user prefers disk storage, it falls back to standard
# OS `/tmp` (tempfile.gettempdir()).  Playlists store track *metadata* so nothing
# is lost when the audio cache is cleared.
def _resolve_music_dir(preference: str = "") -> str:
    if os.environ.get("DECKTUNE_MUSIC_DIR"):
        return os.environ["DECKTUNE_MUSIC_DIR"]
    pref = (preference or "").lower().strip()
    shm = "/dev/shm"
    if pref == "tmp":
        return os.path.join(tempfile.gettempdir(), "decktune-music")
    if os.path.isdir(shm) and os.access(shm, os.W_OK):
        return os.path.join(shm, "decktune-music")
    return os.path.join(tempfile.gettempdir(), "decktune-music")


MUSIC_DIR = _resolve_music_dir()
os.makedirs(MUSIC_DIR, exist_ok=True)

SETTINGS_FILE = os.path.join(decky.DECKY_PLUGIN_SETTINGS_DIR, "decktune.json")
OST_CACHE_FILE = os.path.join(decky.DECKY_PLUGIN_SETTINGS_DIR, "ost-cache-v3.json")

DOWNLOAD_STATE = {"active": False, "title": "", "progress": 0.0, "eta": "", "speed": ""}
STATE_LOCK = threading.Lock()

# ---- file logging to Documents/logs -------------------------------------- #
# We write a human-readable log (with full tracebacks) to the user's Documents
# folder so errors are easy to find, in addition to decky's own logger.
LOG_DIR = os.environ.get("DECKTUNE_LOG_DIR") or os.path.join(
    decky.DECKY_USER_HOME, "Documents", "logs"
)
LOG_FILE = os.path.join(LOG_DIR, "decktune.log")


def _file_log(line: str):
    """Append diagnostics without ever allowing logging to break the plugin.
    yt-dlp runs in a child process, so its own stderr/stdout traceback does not
    pass through the _safe() decorator — we capture it here too."""
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        with open(LOG_FILE, "a", encoding="utf-8", errors="replace") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {line}\n")
            f.flush()
    except Exception:
        pass


def _log_traceback(tag: str):
    tb = traceback.format_exc()
    msg = f"[TRACEBACK:{tag}]\n{tb}"
    _file_log(msg)
    try:
        decky.logger.error(f"[{tag}] {tb[-2000:]}")
    except Exception:
        pass


def _safe(tag: str):
    """Decorator: wrap a callable backend method so it never throws — any error
    is logged (with full traceback) to Documents/logs/decktune.log and a safe
    dict is returned to the UI instead of crashing the plugin."""
    def deco(fn):
        async def wrapper(*args, **kwargs):
            try:
                return await fn(*args, **kwargs)
            except Exception as e:
                _log_traceback(f"{tag}: {e}")
                return {"error": f"{tag}: {e}"}
        wrapper.__name__ = fn.__name__
        return wrapper
    return deco


# --------------------------------------------------------------------------- #
#  Local HTTP streaming server (serves temp/cached audio to the Deck UI)       #
# --------------------------------------------------------------------------- #
def _range_from(ranges: Optional[str], size: int):
    if not ranges:
        return None
    m = re.match(r"bytes=(\d*)-(\d*)", ranges)
    if not m:
        return None
    start_s, end_s = m.group(1), m.group(2)
    start = int(start_s) if start_s else 0
    end = int(end_s) if end_s else size - 1
    if start >= size:
        return None
    end = min(end, size - 1)
    return start, end


class _AudioHandler(BaseHTTPRequestHandler):
    """Serves files from the temporary music cache with HTTP Range support so
    the Steam Deck's <audio> element can seek (skip back / forward)."""

    def log_message(self, *a):  # silence request spam
        pass

    def _path(self):
        p = unquote(urlparse(self.path).path).lstrip("/")
        p = os.path.basename(p)  # security: never traverse outside MUSIC_DIR
        return os.path.join(MUSIC_DIR, p)

    def do_GET(self):
        full = self._path()
        if not os.path.isfile(full):
            self.send_response(404)
            self.end_headers()
            return
        size = os.path.getsize(full)
        ctype, _ = mimetypes.guess_type(full)
        ctype = ctype or "application/octet-stream"
        rng = _range_from(self.headers.get("Range"), size)
        if rng:
            start, end = rng
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(end - start + 1))
        else:
            start, end = 0, size - 1
            self.send_response(200)
            self.send_header("Content-Length", str(size))
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        with open(full, "rb") as f:
            f.seek(start)
            remaining = end - start + 1
            while remaining > 0:
                chunk = f.read(min(64 * 1024, remaining))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    break
                remaining -= len(chunk)


def subprocess_run(cmd, timeout=180):
    """Run a subprocess safely, never raising and never returning non-str,
    so a broken toolchain can't take down the plugin."""
    import subprocess
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout)
        out = (r.stdout or b"").decode("utf-8", errors="replace")
        err = (r.stderr or b"").decode("utf-8", errors="replace")
        return (out + "\n" + err).strip()
    except Exception as e:
        return f"[install failed: {e}]"


class Plugin:
    def __init__(self):
        self.www = None
        self.www_thread = None
        self.port = 0
        self.playlists = {}
        self.favorites = []
        self._working_ytdlp = None
        self._working_ytdlp_supports_js = False
        self._working_js_runtime = None
        self._js_runtime_probed = False
        self._ytdlp_probe_lock = threading.Lock()
        self._appid_name_cache = {}
        self.soundtracks = SoundtrackResolver(
            run_ytdlp=self._run_ytdlp,
            make_track=self._track_from_info,
            cache_file=OST_CACHE_FILE,
            logger=_file_log,
        )

    # ------------------------------------------------------------------ #
    #  lifecycle                                                         #
    # ------------------------------------------------------------------ #
    async def _main(self):
        decky.logger.info("DeckTune starting up")
        _file_log("=== DeckTune started ===")
        _file_log(f"log dir: {LOG_DIR} | log file: {LOG_FILE}")
        self.www = None
        self.www_thread = None
        try:
            self._start_server()
        except Exception as e:
            _log_traceback("_main:start_server")
        # load persisted settings
        try:
            settings = self._read_settings()
            self.playlists = settings.get("playlists", {})
            self.favorites = settings.get("favorites", [])
            self._update_music_dir(settings.get("cache_storage", "shm"))
        except Exception as e:
            _log_traceback("_main:load_settings")
        _file_log(f"DeckTune ready. Music dir: {MUSIC_DIR}, port={self.port}")
        decky.logger.info(f"DeckTune ready. Music dir: {MUSIC_DIR}")

    async def _unload(self):
        self._stop_server()
        decky.logger.info("DeckTune unloaded")

    async def _uninstall(self):
        decky.logger.info("DeckTune uninstalled - temp cache left for manual cleanup")
        # We leave the temp dir alone; it lives in OS scratch space anyway.

    # ------------------------------------------------------------------ #
    #  helpers                                                           #
    # ------------------------------------------------------------------ #
    def _read_settings(self) -> dict:
        try:
            with open(SETTINGS_FILE, "r") as f:
                return json.load(f)
        except Exception:
            return {}

    def _write_settings(self, data: dict):
        try:
            os.makedirs(os.path.dirname(SETTINGS_FILE), exist_ok=True)
            with open(SETTINGS_FILE, "w") as f:
                json.dump(data, f, indent=2)
            # Session keys and API secrets must not be readable by other local users.
            try:
                os.chmod(SETTINGS_FILE, 0o600)
            except OSError:
                pass
        except Exception as e:
            decky.logger.error(f"settings write failed: {e}")

    def _start_server(self):
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.bind(("127.0.0.1", 0))  # ephemeral port, loopback only
            self.port = sock.getsockname()[1]
            sock.close()
            self.www = ThreadingHTTPServer(("127.0.0.1", self.port), _AudioHandler)
            self.www_thread = threading.Thread(target=self.www.serve_forever, daemon=True)
            self.www_thread.start()
            decky.logger.info(f"Streaming server on http://127.0.0.1:{self.port}")
        except Exception as e:
            decky.logger.error(f"could not start server: {e}")
            self.port = 0

    def _stop_server(self):
        if self.www:
            self.www.shutdown()
            self.www = None

    # Words that mark a result as a *video* (music video, gameplay, trailer,
    # etc.) rather than a plain song/audio upload. We use these to separate
    # real songs from videos in the UI.
    _VIDEO_MARKERS = (
        "official video", "music video", "official audio", "lyric video", "mv ",
        "live at", "full gameplay", "walkthrough", "let's play", "longplay",
        "trailer", "no commentary", "1080p", "4k", "60fps", "60 fps",
        "reaction", "gameplay", "story mode", "all endings", "speedrun",
        "cover by", "visualizer", "full movie", "reupload", "extended cut",
        "official trailer",
    )

    @staticmethod
    def _classify(e: dict) -> str:
        """Return 'song' or 'video' based on the title/uploader of a result.
        DeckTune only plays music, so anything that looks like a video (music
        video, gameplay, trailer, etc.) is filtered out before it reaches the UI."""
        title = (e.get("title") or "").lower()
        uploader = (e.get("uploader") or "").lower()
        text = f"{title} {uploader}"
        for m in Plugin._VIDEO_MARKERS:
            if m in text:
                return "video"
        return "song"

    def _track_from_info(self, e: dict) -> dict:
        """Convert yt-dlp metadata from YouTube *or any supported album site*.

        Flat playlist entries often omit ``webpage_url`` and expose a bare video
        id in ``url``.  Conversely Bandcamp/SoundCloud entries use a full URL and
        ids that are not safe as filenames.  Keep both cases explicit.
        """
        raw_url = e.get("webpage_url") or e.get("original_url") or e.get("url") or ""
        item_id = str(e.get("id") or "")
        if isinstance(raw_url, str) and raw_url.startswith(("http://", "https://")):
            webpage_url = raw_url
        elif item_id:
            webpage_url = f"https://www.youtube.com/watch?v={item_id}"
        else:
            webpage_url = ""

        thumbnail = e.get("thumbnail") or ""
        if not thumbnail and isinstance(e.get("thumbnails"), list):
            candidates = [t.get("url") for t in e["thumbnails"] if isinstance(t, dict) and t.get("url")]
            thumbnail = candidates[-1] if candidates else ""
        duration = e.get("duration") or 0
        try:
            duration = float(duration)
        except (TypeError, ValueError):
            duration = 0
        if not item_id and webpage_url:
            item_id = stable_cache_key(webpage_url)

        extractor = str(e.get("extractor_key") or e.get("extractor") or "").lower()
        source = "youtube" if "youtube" in extractor or "youtu" in webpage_url else extractor
        return {
            "id": item_id,
            "title": e.get("track") or e.get("title") or "Unknown",
            "uploader": e.get("artist") or e.get("creator") or e.get("uploader") or e.get("channel") or "Unknown Artist",
            "channel_id": e.get("channel_id") or e.get("uploader_id") or "",
            "duration": duration,
            "thumbnail": thumbnail,
            "webpage_url": webpage_url,
            "url": webpage_url,
            "cache_key": stable_cache_key(webpage_url, item_id),
            "source": source or "unknown",
            "type": "song",
        }

    # ------------------------------------------------------------------ #
    #  yt-dlp (subprocess-isolated)                                      #
    # ------------------------------------------------------------------ #
    def _ytdlp_candidates(self):
        """Commands for independent yt-dlp builds, in preferred order."""
        candidates = []
        if os.path.isfile(BIN_YTDLP):
            candidates.append([BIN_YTDLP])
        if os.path.isfile(BIN_YTDLP_PY):
            # Invoke the zipapp with Decky's known-working interpreter instead
            # of trusting a shebang/PATH that differs between SteamOS releases.
            candidates.append([sys.executable or "/usr/bin/python3", BIN_YTDLP_PY])
        sysbin = shutil.which("yt-dlp")
        if sysbin and all(sysbin not in command for command in candidates):
            candidates.append([sysbin])
        return candidates

    def _find_ytdlp(self, force_probe=False):
        """Return a yt-dlp command that was proven executable with ``--version``.

        Merely checking that a file exists hid glibc/permission failures.  The
        bundled zipapp provides an automatic fallback for those systems.
        """
        import subprocess
        with self._ytdlp_probe_lock:
            if self._working_ytdlp and not force_probe:
                return list(self._working_ytdlp)
            self._working_ytdlp = None
            self._working_ytdlp_supports_js = False
            for command in self._ytdlp_candidates():
                try:
                    probe = subprocess.run(
                        command + ["--ignore-config", "--version"],
                        capture_output=True,
                        timeout=30,
                        env=dict(os.environ),
                    )
                    version = ((probe.stdout or b"") + (probe.stderr or b"")).decode(
                        "utf-8", errors="replace"
                    ).strip()
                    if probe.returncode == 0 and version:
                        self._working_ytdlp = list(command)
                        version_line = version.splitlines()[0]
                        version_match = re.search(r"(20\d{2})[.-](\d{1,2})[.-](\d{1,2})", version_line)
                        if version_match:
                            parsed_version = tuple(int(part) for part in version_match.groups())
                            self._working_ytdlp_supports_js = parsed_version >= (2025, 11, 12)
                        _file_log(f"[yt-dlp] selected {command!r}, version={version_line}")
                        return list(command)
                    _file_log(
                        f"[yt-dlp] rejected {command!r}, exit={probe.returncode}: {version[-500:]}"
                    )
                except Exception as exc:
                    _file_log(f"[yt-dlp] probe failed for {command!r}: {type(exc).__name__}: {exc}")
            return None

    def _find_js_runtime(self):
        """Probe the bundled QuickJS runtime required for full YouTube support."""
        import subprocess
        with self._ytdlp_probe_lock:
            if self._js_runtime_probed:
                return self._working_js_runtime
            self._js_runtime_probed = True
            if not os.path.isfile(BIN_QJS):
                return None
            try:
                probe = subprocess.run(
                    [BIN_QJS, "-e", "void 0"],
                    capture_output=True,
                    timeout=15,
                    env=dict(os.environ),
                )
                if probe.returncode == 0:
                    self._working_js_runtime = f"quickjs:{BIN_QJS}"
                    return self._working_js_runtime
                error = ((probe.stdout or b"") + (probe.stderr or b"")).decode(
                    "utf-8", errors="replace"
                )
                _file_log(f"[yt-dlp] bundled QuickJS unavailable: {error[-500:]}")
            except Exception as exc:
                _file_log(f"[yt-dlp] bundled QuickJS probe failed: {type(exc).__name__}: {exc}")
            return None

    def _run_ytdlp(self, args, timeout=180, cwd=None):
        """Run yt-dlp in a child process and return ``(exit_code, combined_output)``."""
        import subprocess
        base = self._find_ytdlp()
        if not base:
            return (2, "no working yt-dlp distribution found")
        normalized_args = list(args)
        if "--ignore-config" not in normalized_args:
            normalized_args.insert(0, "--ignore-config")
        js_runtime = self._find_js_runtime()
        if self._working_ytdlp_supports_js and js_runtime and "--js-runtimes" not in normalized_args:
            normalized_args[1:1] = ["--js-runtimes", js_runtime]
        command = base + normalized_args
        env = dict(os.environ)
        try:
            r = subprocess.run(
                command,
                capture_output=True,
                timeout=timeout,
                cwd=cwd,
                env=env,
            )
            out = (r.stdout or b"").decode("utf-8", errors="replace")
            err = (r.stderr or b"").decode("utf-8", errors="replace")
            combined = out + ("\n" + err if err else "")
            # Successful playlist JSON can be megabytes; log a summary/tail while
            # preserving enough error output for diagnosis.
            diagnostic = combined if r.returncode else combined[-2000:]
            _file_log(
                "[yt-dlp] exit=%s command=%r output_bytes=%s\n%s"
                % (r.returncode, command, len(combined), diagnostic.rstrip())
            )
            return (r.returncode, combined)
        except Exception as e:
            msg = f"yt-dlp launch failed: {type(e).__name__}: {e}"
            _file_log(f"[yt-dlp] {msg}\n{traceback.format_exc()}")
            # A replaced/corrupt executable may have appeared after probing.
            self._working_ytdlp = None
            return (1, msg)

    def _search_json(self, query: str, limit: int):
        """Run a flat video search and robustly recover its JSON document."""
        code, text = self._run_ytdlp([
            "--dump-single-json", "--flat-playlist", "--no-warnings",
            "--skip-download", f"ytsearch{max(1, int(limit))}:{query}",
        ], timeout=120)
        documents = [value for value in parse_json_documents(text) if isinstance(value, dict)]
        if code != 0 and not documents:
            decky.logger.warn(f"yt-dlp search failed ({code}): {text[-200:]}")
            return None
        return max(documents, key=lambda value: len(value.get("entries") or []), default=None)

    # ------------------------------------------------------------------ #
    #  search / discover                                                 #
    # ------------------------------------------------------------------ #
    @_safe("search")
    async def search(self, query: str, limit: int = 20):
        """Full-text search across YouTube. Returns ONLY songs (no videos) —
        video-looking results (music videos, gameplay, trailers) are filtered
        out so DeckTune stays a music player."""
        out = []
        # fetch extra so filtering to songs still returns `limit` results
        data = self._search_json(query, limit * 3)
        if not data:
            return out
        for e in (data.get("entries") or []):
            if not e:
                continue
            if self._classify(e) == "video":
                continue
            out.append(self._track_from_info(e))
            if len(out) >= limit:
                break
        return out

    async def search_songs(self, query: str, limit: int = 20):
        """Alias of search: returns only songs."""
        return await self.search(query, limit)

    async def search_videos(self, query: str, limit: int = 20):
        """Kept for API compatibility but never used — DeckTune only plays music."""
        return []

    @_safe("get_recommendations")
    async def get_recommendations(self, track_id: str, limit: int = 12):
        """'Related to this track' - pull the video info then expand the search
        on its artist for a light-weight recommendation feed."""
        # get uploader/title via a single-video dump
        code, text = self._run_ytdlp([
            "--dump-single-json", "--no-warnings", "--skip-download",
            f"https://www.youtube.com/watch?v={track_id}",
        ], timeout=60)
        uploader, title = "", ""
        documents = [value for value in parse_json_documents(text) if isinstance(value, dict)]
        if documents:
            info = documents[0]
            uploader = info.get("uploader") or info.get("channel") or ""
            title = info.get("title") or ""
        if not uploader and not title:
            return []
        return await self.search(f"{uploader} {title}", limit)

    @_safe("get_ost_details")
    async def get_ost_details(self, game_name: str, force_refresh: bool = False):
        """Return the complete OST plus its source/completeness diagnostics.

        Resolution runs in a worker thread because a 100+ track album extraction
        must not block Decky's Python event loop.
        """
        return await asyncio.to_thread(
            self.soundtracks.resolve,
            game_name,
            0,  # zero explicitly means every track
            bool(force_refresh),
        )

    @_safe("get_ost_for_game")
    async def get_ost_for_game(self, game_name: str, limit: int = 0):
        """Compatibility route: return tracks only, in authoritative album order."""
        result = await asyncio.to_thread(
            self.soundtracks.resolve,
            game_name,
            max(0, int(limit or 0)),
            False,
        )
        return result.get("tracks", []) if isinstance(result, dict) else []

    @_safe("get_songs_for_game")
    async def get_songs_for_game(self, game_name: str, limit: int = 30):
        """Last-resort related songs, explicitly using estimated numeric order."""
        tracks = await self.search(f"{game_name} soundtrack", limit)
        if not isinstance(tracks, list):
            return []
        tracks.sort(key=lambda track: fallback_track_sort_key(track, game_name))
        return tracks

    # ------------------------------------------------------------------ #
    #  download / play                                                   #
    # ------------------------------------------------------------------ #
    @_safe("prepare_track")
    async def prepare_track(self, track: dict):
        """Download (if not cached) a track into the temp music dir and return a
        playable local URL plus a resolved local file path. NEVER raises — on any
        failure it returns a safe dict so the plugin can't throw a traceback."""
        failed = {"url": "", "path": "", "cached": False, "error": ""}
        track_id = str(track.get("id") or "")
        url = str(track.get("webpage_url") or track.get("url") or "")
        if not url and track_id:
            url = f"https://www.youtube.com/watch?v={track_id}"
        if not url:
            failed["error"] = "no track URL"
            return failed
        # Never interpolate an extractor-provided id directly into a path/glob.
        cache_key = stable_cache_key(url, str(track.get("cache_key") or track_id))
        for f in glob.glob(os.path.join(MUSIC_DIR, f"{cache_key}.*")):
            if f.endswith((".m4a", ".opus", ".webm", ".mp3", ".ogg", ".aac")):
                return self._playable(f)
        with STATE_LOCK:
            DOWNLOAD_STATE["active"] = True
            DOWNLOAD_STATE["title"] = track.get("title", "")
            DOWNLOAD_STATE["progress"] = 0.0
        try:
            # prefer opus (webm) which the Deck's Chromium plays natively, then m4a
            code, text = self._run_ytdlp([
                "-f", "bestaudio[acodec=opus]/bestaudio[ext=m4a]/bestaudio[acodec=aac]/bestaudio",
                "--no-playlist", "--no-warnings",
                "-o", os.path.join(MUSIC_DIR, f"{cache_key}.%(ext)s"),
                url,
            ], timeout=300)
            if code != 0:
                decky.logger.error(f"download failed: {text[-300:]}")
                failed["error"] = text[-200:]
                return failed
            # find the produced file
            for f in glob.glob(os.path.join(MUSIC_DIR, f"{cache_key}.*")):
                if f.endswith((".m4a", ".opus", ".webm", ".mp3", ".ogg", ".aac")):
                    return self._playable(f)
            failed["error"] = "no audio file produced"
            return failed
        except Exception as e:
            decky.logger.error(f"prepare_track error: {e}")
            failed["error"] = str(e)
            return failed
        finally:
            with STATE_LOCK:
                DOWNLOAD_STATE["active"] = False

    def _playable(self, file: str):
        port = getattr(self, "port", 0) or 0
        return {
            "url": f"http://127.0.0.1:{port}/{os.path.basename(file)}",
            "path": file,
            "cached": os.path.exists(file),
        }

    @_safe("get_download_state")
    async def get_download_state(self):
        with STATE_LOCK:
            return dict(DOWNLOAD_STATE)

    @_safe("get_stream_base")
    async def get_stream_base(self):
        return f"http://127.0.0.1:{self.port}"

    # ------------------------------------------------------------------ #
    #  Last.fm scrobbling                                                #
    # ------------------------------------------------------------------ #
    # Last.fm requires every write/auth request to be signed with the
    # developer application's shared secret.  The secret and the resulting
    # session key remain in this backend-only settings file; they are never
    # returned to the browser/UI.
    _LASTFM_URL = "https://ws.audioscrobbler.com/2.0/"

    def _lastfm_settings(self):
        return self._read_settings().get("lastfm", {})

    def _lastfm_call(self, method, params):
        cfg = self._lastfm_settings()
        key, secret = str(cfg.get("api_key", "")).strip(), str(cfg.get("api_secret", "")).strip()
        if not key or not secret:
            raise ValueError("Add a Last.fm API key and shared secret first.")
        payload = {"method": method, "api_key": key, "format": "json"}
        payload.update({k: str(v) for k, v in params.items() if v is not None and str(v) != ""})
        signature = "".join(k + payload[k] for k in sorted(payload) if k not in ("format",)) + secret
        payload["api_sig"] = hashlib.md5(signature.encode("utf-8")).hexdigest()
        body = urllib.parse.urlencode(payload).encode("utf-8")
        request = urllib.request.Request(self._LASTFM_URL, data=body, headers={"User-Agent": "DeckTune/0.3", "Content-Type": "application/x-www-form-urlencoded"})
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                result = json.loads(response.read().decode("utf-8"))
        except Exception as e:
            raise RuntimeError(f"Last.fm request failed: {e}")
        if "error" in result:
            raise RuntimeError(result.get("message", "Last.fm rejected the request"))
        return result

    def _lastfm_track_params(self, track):
        # Search results do not always have album metadata.  Artist/title are
        # the required Last.fm fields, so send only trustworthy optional data.
        return {
            "artist": str(track.get("uploader") or "Unknown artist")[:1000],
            "track": str(track.get("canonical_title") or track.get("title") or "Unknown track")[:1000],
            "album": str(track.get("album") or "")[:1000],
            "duration": max(0, int(float(track.get("duration") or 0))),
        }

    @_safe("lastfm_status")
    async def lastfm_status(self):
        cfg = self._lastfm_settings()
        return {"configured": bool(cfg.get("api_key") and cfg.get("api_secret")), "connected": bool(cfg.get("session_key")), "username": cfg.get("username", "")}

    @_safe("lastfm_configure")
    async def lastfm_configure(self, api_key: str, api_secret: str):
        api_key, api_secret = (api_key or "").strip(), (api_secret or "").strip()
        if not api_key or not api_secret:
            return {"error": "Both the API key and shared secret are required."}
        data = self._read_settings()
        data["lastfm"] = {"api_key": api_key, "api_secret": api_secret}
        self._write_settings(data)
        return {"ok": True}

    @_safe("lastfm_begin_auth")
    async def lastfm_begin_auth(self):
        result = self._lastfm_call("auth.getToken", {})
        token = result.get("token")
        if not token:
            raise RuntimeError("Last.fm did not return an authorisation token")
        data = self._read_settings()
        data.setdefault("lastfm", {})["pending_token"] = token
        self._write_settings(data)
        return {"url": "https://www.last.fm/api/auth/?" + urllib.parse.urlencode({"api_key": data["lastfm"]["api_key"], "token": token})}

    @_safe("lastfm_finish_auth")
    async def lastfm_finish_auth(self):
        cfg = self._lastfm_settings()
        token = cfg.get("pending_token")
        if not token:
            return {"error": "Choose Connect first, approve DeckTune in Last.fm, then try again."}
        result = self._lastfm_call("auth.getSession", {"token": token})
        session = result.get("session") or {}
        if not session.get("key"):
            raise RuntimeError("Last.fm did not return a session key; approve the request in your browser first.")
        data = self._read_settings()
        lf = data.setdefault("lastfm", {})
        lf["session_key"] = session["key"]
        lf["username"] = session.get("name", "")
        lf.pop("pending_token", None)
        self._write_settings(data)
        return {"ok": True, "username": lf["username"]}

    @_safe("lastfm_disconnect")
    async def lastfm_disconnect(self):
        data = self._read_settings()
        lf = data.setdefault("lastfm", {})
        for field in ("session_key", "username", "pending_token"):
            lf.pop(field, None)
        self._write_settings(data)
        return True

    @_safe("lastfm_now_playing")
    async def lastfm_now_playing(self, track: dict):
        cfg = self._lastfm_settings()
        if not cfg.get("session_key"):
            return {"skipped": "not connected"}
        params = self._lastfm_track_params(track or {})
        params["sk"] = cfg["session_key"]
        self._lastfm_call("track.updateNowPlaying", params)
        return {"ok": True}

    @_safe("lastfm_scrobble")
    async def lastfm_scrobble(self, track: dict, started_at: int):
        cfg = self._lastfm_settings()
        if not cfg.get("session_key"):
            return {"skipped": "not connected"}
        params = self._lastfm_track_params(track or {})
        if params["duration"] and params["duration"] <= 30:
            return {"skipped": "track is too short for Last.fm"}
        params.update({"sk": cfg["session_key"], "timestamp": max(1, int(started_at))})
        self._lastfm_call("track.scrobble", params)
        return {"ok": True}

    # ------------------------------------------------------------------ #
    #  playlists / favorites (persisted to JSON settings)                #
    # ------------------------------------------------------------------ #
    @_safe("get_playlists")
    async def get_playlists(self):
        return {"playlists": self.playlists, "favorites": self.favorites}

    @_safe("save_playlists")
    async def save_playlists(self, playlists: dict, favorites: list):
        self.playlists = playlists or {}
        self.favorites = favorites or []
        data = self._read_settings()
        data["playlists"] = self.playlists
        data["favorites"] = self.favorites
        self._write_settings(data)
        return True

    # ------------------------------------------------------------------ #
    #  game detection  (Steam name passed from the front-end hook, plus   #
    #  raw non-Steam process sniffing for e.g. undertaleyellow.exe)       #
    # ------------------------------------------------------------------ #
    _KNOWN_GAMES = {
        "undertaleyellow.exe": "Undertale Yellow",
        "undertale.exe": "Undertale",
        "deltarune.exe": "Deltarune",
        "oneshot.exe": "OneShot",
        "celeste.exe": "Celeste",
        "hades.exe": "Hades",
        "hollowknight.exe": "Hollow Knight",
        "terraria.exe": "Terraria",
        "stardewvalley.exe": "Stardew Valley",
        "cuphead.exe": "Cuphead",
        "gris.exe": "GRIS",
        "deadcells.exe": "Dead Cells",
        "omori.exe": "OMORI",
        "persona5.exe": "Persona 5",
        "nierautomata.exe": "NieR: Automata",
        "beamng.drive.exe": "BeamNG.drive",
        "beamngdrive.exe": "BeamNG.drive",
        "beamng.drive": "BeamNG.drive",
        "beamng": "BeamNG.drive",
    }

    @staticmethod
    def _clean_name(raw: str) -> str:
        return clean_game_name(raw)

    # Infrastructure filtering is defined in game_detection.py. It uses exact
    # names and explicit prefixes; blanket substring checks reject real games.

    # Paths that indicate a process lives inside a Steam game's install dir.
    _STEAM_GAME_PATHS = (
        "/steamapps/common/",
        "/steamapps/compatdata/",
    )

    def _is_skip(self, name_lower: str) -> bool:
        """Exact/prefix helper filtering (never broad substring matching)."""
        return process_is_skipped(name_lower)

    def _resolve_steam_name_from_path(self, exe_path: str) -> Optional[str]:
        """If exe_path is inside a steamapps/common/ folder, try to find the
        game name from the corresponding appmanifest_*.acf file."""
        low = exe_path.lower()
        for marker in self._STEAM_GAME_PATHS:
            idx = low.find(marker)
            if idx < 0:
                continue
            steamapps_dir = exe_path[:idx + len("/steamapps")]
            # Proton paths carry the app id directly:
            #   steamapps/compatdata/<appid>/pfx/...
            if marker.endswith("/compatdata/"):
                after = exe_path[idx + len(marker):]
                appid = after.split("/", 1)[0]
                resolved = self._resolve_steam_name_from_appid(appid)
                if resolved:
                    return resolved
                continue
            # For common/ path: extract the game folder name
            if "/common/" in low[idx:]:
                after = exe_path[idx + len(marker):]
                game_folder = after.split("/")[0] if "/" in after else after
                # Look for an appmanifest that references this installdir
                try:
                    for acf in glob.glob(os.path.join(steamapps_dir, "appmanifest_*.acf")):
                        try:
                            with open(acf, "r", errors="replace") as f:
                                content = f.read()
                            # Quick VDF parse: find "installdir" and "name"
                            installdir_match = re.search(r'"installdir"\s+"([^"]+)"', content, re.IGNORECASE)
                            name_match = re.search(r'"name"\s+"([^"]+)"', content)
                            if installdir_match and name_match:
                                if installdir_match.group(1).lower() == game_folder.lower():
                                    return name_match.group(1)
                        except Exception:
                            continue
                except Exception:
                    pass
                # If no manifest match, use the folder name as-is
                if game_folder:
                    return self._clean_name(game_folder)
            break
        return None

    def _resolve_steam_name_from_env(self, pid: str) -> Optional[str]:
        """Try to read SteamAppId from /proc/<pid>/environ and resolve the
        game name from the appmanifest files."""
        try:
            with open(f"/proc/{pid}/environ", "rb") as f:
                env_bytes = f.read()
            pairs = env_bytes.split(b"\0")
            appids = []
            accepted = {"SteamAppId", "SteamAppID", "SteamGameId", "STEAM_COMPAT_APP_ID"}
            for pair in pairs:
                try:
                    decoded = pair.decode("utf-8", errors="replace")
                    key, separator, value = decoded.partition("=")
                    if separator and key in accepted and value.strip().isdigit():
                        appids.append(value.strip())
                except Exception:
                    continue
            for appid in appids:
                if appid != "0":
                    resolved = self._resolve_steam_name_from_appid(appid)
                    if resolved:
                        return resolved
        except Exception:
            pass
        return None

    def _find_steam_library_paths(self) -> List[str]:
        """Find all Steam library steamapps folders."""
        paths: List[str] = []
        home = os.path.expanduser("~")
        # Common Steam install paths
        candidates = [
            os.path.join(home, ".steam", "root", "steamapps"),
            os.path.join(home, ".steam", "steam", "steamapps"),
            os.path.join(home, ".local", "share", "Steam", "steamapps"),
            # Flatpak Steam
            os.path.join(home, ".var", "app", "com.valvesoftware.Steam", "data", "Steam", "steamapps"),
        ]
        for c in candidates:
            if os.path.isdir(c):
                paths.append(c)
                # Also parse libraryfolders.vdf for additional library paths
                vdf = os.path.join(c, "libraryfolders.vdf")
                if os.path.isfile(vdf):
                    try:
                        with open(vdf, "r", errors="replace") as f:
                            for line in f:
                                m = re.search(r'"path"\s+"([^"]+)"', line)
                                if m:
                                    extra = os.path.join(m.group(1), "steamapps")
                                    if os.path.isdir(extra) and extra not in paths:
                                        paths.append(extra)
                    except Exception:
                        pass
        return list(dict.fromkeys(paths))

    def _find_shortcuts_files(self) -> List[str]:
        """Find binary non-Steam shortcut registries for every local account."""
        home = os.path.expanduser("~")
        roots = [
            os.path.join(home, ".steam", "root"),
            os.path.join(home, ".steam", "steam"),
            os.path.join(home, ".local", "share", "Steam"),
            os.path.join(home, ".var", "app", "com.valvesoftware.Steam", "data", "Steam"),
        ]
        files: List[str] = []
        for root in roots:
            files.extend(glob.glob(os.path.join(root, "userdata", "*", "config", "shortcuts.vdf")))
        return list(dict.fromkeys(files))

    def _resolve_steam_name_from_appid(self, appid: Any) -> Optional[str]:
        """Resolve native Steam IDs and modern/legacy non-Steam shortcut IDs."""
        normalized = normalize_steam_appid(appid)
        if not normalized:
            return None
        if normalized in self._appid_name_cache:
            return self._appid_name_cache[normalized]
        for lib_path in self._find_steam_library_paths():
            acf = os.path.join(lib_path, f"appmanifest_{normalized}.acf")
            if not os.path.isfile(acf):
                continue
            try:
                with open(acf, "r", errors="replace") as handle:
                    content = handle.read()
                match = re.search(r'"name"\s+"([^"]+)"', content)
                if match:
                    self._appid_name_cache[normalized] = match.group(1)
                    return match.group(1)
            except Exception:
                continue
        # New Steam clients store a generated appid in shortcuts.vdf; older
        # versions derive it via CRC32. The helper supports both representations.
        shortcut_name = shortcut_name_for_appid(self._find_shortcuts_files(), normalized)
        if shortcut_name:
            self._appid_name_cache[normalized] = shortcut_name
        return shortcut_name

    def _focused_emulator_window(self) -> Optional[dict]:
        """Best-effort X11/gamescope window-title fallback for UI-launched ROMs."""
        import subprocess
        xprop = shutil.which("xprop")
        if not xprop:
            return None
        displays = []
        if os.environ.get("DISPLAY"):
            displays.append(os.environ["DISPLAY"])
        displays.extend([":0", ":1"])
        for display in dict.fromkeys(displays):
            try:
                root = subprocess.run(
                    [xprop, "-display", display, "-root", "_NET_ACTIVE_WINDOW"],
                    capture_output=True, timeout=2,
                )
                text = (root.stdout or b"").decode("utf-8", errors="replace")
                window_match = re.search(r"0x[0-9a-f]+", text, flags=re.I)
                if root.returncode != 0 or not window_match or window_match.group(0) == "0x0":
                    continue
                details = subprocess.run(
                    [xprop, "-display", display, "-id", window_match.group(0),
                     "_NET_WM_NAME", "WM_NAME", "_NET_WM_PID"],
                    capture_output=True, timeout=2,
                )
                output = (details.stdout or b"").decode("utf-8", errors="replace")
                titles = re.findall(r'(?:_NET_WM_NAME|WM_NAME)[^=]*=\s*"([^"]+)"', output)
                game_name = None
                for title in titles:
                    game_name = emulator_window_name(title)
                    if game_name:
                        break
                if not game_name:
                    continue
                pid_match = re.search(r"_NET_WM_PID[^=]*=\s*(\d+)", output)
                pid = int(pid_match.group(1)) if pid_match else 0
                process = ""
                if pid:
                    try:
                        with open(f"/proc/{pid}/comm", "r", errors="replace") as handle:
                            process = handle.read().strip()
                    except Exception:
                        pass
                return {"name": game_name, "pid": pid, "process": process, "display": display}
            except Exception:
                continue
        return None

    def _sniff_processes(self, process_hint: str = "") -> Optional[dict]:
        """Score /proc evidence for raw, Proton, native, and emulated games.

        Directory iteration order is not meaningful, so every candidate gets an
        explicit confidence score and process start time. This replaces the old
        "first .exe wins" behavior that could select launchers and helpers.
        """
        if not os.path.isdir("/proc"):
            return None

        candidates = []
        hint_base = process_hint.replace("\\", "/").rsplit("/", 1)[-1].strip().lower()
        hint_name = self._clean_name(process_hint) if process_hint and not self._is_skip(hint_base) else ""

        def valid_title(name: str) -> bool:
            normalized = re.sub(r"[^a-z0-9]+", " ", name.casefold()).strip()
            non_games = (
                "steam linux runtime", "steamworks common redistributables",
                "proton experimental", "proton hotfix", "steam controller configs",
                "vulkan shader", "compatibility tool",
            )
            generic_processes = {
                "retroarch", "dolphin", "dolphin emu", "dolphin emulator", "pcsx2", "rpcs3", "cemu",
                "yuzu", "suyu", "ryujinx", "duckstation", "xemu", "mgba", "melonds",
                "citra", "ppsspp", "heroic", "heroic games launcher", "lutris", "bottles",
            }
            return (
                bool(name.strip())
                and normalized not in generic_processes
                and not normalized.endswith(" emulator")
                and not any(marker in normalized for marker in non_games)
            )

        def add(score: int, start_time: int, name: str, process: str, source: str, pid: str):
            clean = (name or "").strip()
            if score >= 400 and valid_title(clean):
                candidates.append((score, start_time, clean, process, source, pid))

        focused_window = self._focused_emulator_window()
        if focused_window:
            add(
                process_candidate_score(emulator_rom=True, focused=True),
                0,
                focused_window["name"],
                focused_window.get("process", ""),
                "emulator_window",
                str(focused_window.get("pid") or ""),
            )

        for pid in os.listdir("/proc"):
            if not pid.isdigit():
                continue
            comm = ""
            parts: List[str] = []
            exe_link = ""
            start_time = 0
            try:
                with open(f"/proc/{pid}/comm", "r", errors="replace") as handle:
                    comm = handle.read().strip()
            except Exception:
                pass
            try:
                with open(f"/proc/{pid}/cmdline", "rb") as handle:
                    parts = [part.decode("utf-8", errors="replace") for part in handle.read().split(b"\0") if part]
            except Exception:
                pass
            try:
                exe_link = os.readlink(f"/proc/{pid}/exe")
            except Exception:
                pass
            try:
                with open(f"/proc/{pid}/stat", "r", errors="replace") as handle:
                    # Field 22 is process start time. Splitting after the final ')'
                    # avoids spaces inside the executable's comm field.
                    stat_tail = handle.read().rsplit(")", 1)[1].split()
                    start_time = int(stat_tail[19])
            except Exception:
                pass

            process_name = (exe_link.replace("\\", "/").rsplit("/", 1)[-1] or comm).strip()
            all_text = " ".join([comm, exe_link] + parts).casefold()
            focused = bool(
                hint_base
                and (
                    hint_base == comm.casefold()
                    or hint_base == process_name.casefold()
                    or hint_base in [part.replace("\\", "/").rsplit("/", 1)[-1].casefold() for part in parts]
                )
            )

            # Emulator processes themselves are helpers, but their command line
            # usually carries the exact ROM path. Resolve this before skip checks.
            rom_name = emulator_rom_name(parts or [comm, exe_link])
            if rom_name:
                add(
                    process_candidate_score(emulator_rom=True, focused=focused),
                    start_time, rom_name, process_name, "emulator", pid,
                )

            # Curated aliases are highest confidence and also recover concatenated
            # executable names such as undertaleyellow.exe.
            for key, known_name in self._KNOWN_GAMES.items():
                if key.casefold() in all_text:
                    add(process_candidate_score(known=True, focused=focused), start_time, known_name, process_name, "known", pid)
                    break

            # Steam/Proton environments and install paths are authoritative even
            # when the visible executable is a Wine/pressure-vessel helper.
            steam_name = self._resolve_steam_name_from_env(pid)
            if steam_name:
                add(process_candidate_score(steam_name=True, focused=focused), start_time, steam_name, process_name, "steam_env", pid)
            if exe_link:
                path_name = self._resolve_steam_name_from_path(exe_link)
                if path_name:
                    add(process_candidate_score(steam_name=True, game_path=True, focused=focused), start_time, path_name, process_name, "steam_path", pid)

            # Wine/Proton may expose the actual game only as a command argument.
            # Inspect individual tokens so a greedy regex cannot absorb a path or
            # another executable. Helper .exe names are explicitly penalized.
            windows_token = ""
            for token in reversed(parts + [comm, exe_link]):
                token_base = token.replace("\\", "/").rsplit("/", 1)[-1].strip().strip('"\'')
                if not token_base.casefold().endswith(".exe"):
                    continue
                lower = token_base.casefold()
                if self._is_skip(lower) or any(marker in lower for marker in HELPER_MARKERS):
                    continue
                windows_token = token_base
                break
            if windows_token:
                add(
                    process_candidate_score(windows_exe=True, focused=focused),
                    start_time, self._clean_name(windows_token), windows_token, "windows_exe", pid,
                )

            # Skip known infrastructure before considering a native basename.
            if self._is_skip(comm.casefold()) or self._is_skip(process_name.casefold()):
                continue

            # Focus events from SteamClient.System.UI let raw Desktop/Gaming Mode
            # binaries qualify without guessing from every process on the system.
            if focused and hint_name:
                add(process_candidate_score(focused=True), start_time, hint_name, process_name, "focused", pid)

            # Native games launched outside Steam have no app id. Restrict this
            # heuristic to conventional game directories to avoid desktop apps.
            path_lower = exe_link.casefold().replace("\\", "/")
            game_path = any(marker in path_lower for marker in (
                "/games/", "/game/", "/gog games/", "/itch/", "/heroic/",
                "/steamapps/common/", "/run/media/", "/mnt/games/",
            ))
            if game_path and process_name and not any(marker in process_name.casefold() for marker in HELPER_MARKERS):
                add(
                    process_candidate_score(game_path=True, focused=focused) + 180,
                    start_time, self._clean_name(process_name), process_name, "native_path", pid,
                )

        # A focus hint remains useful when hidepid/container boundaries prevent
        # Decky's backend from reading the game's /proc entry.
        if hint_name:
            add(process_candidate_score(focused=True), 0, hint_name, process_hint, "focus_hint", "")

        if not candidates:
            return None
        # Score first, then newest process, then title for deterministic tests.
        score, _started, name, process, source, pid = max(
            candidates, key=lambda item: (item[0], item[1], item[2].casefold())
        )
        return {
            "name": name,
            "process": process,
            "source": source,
            "pid": int(pid) if pid.isdigit() else 0,
            "confidence": min(1.0, round(score / 1000.0, 2)),
        }

    @_safe("detect_game")
    async def detect_game(
        self,
        steam_name: str = "",
        app_id: Any = 0,
        process_hint: str = "",
    ):
        """Fuse Steam UI, appmanifest/shortcuts.vdf, focus, and /proc evidence."""
        frontend_name = (steam_name or "").strip()
        normalized_appid = normalize_steam_appid(app_id)
        appid_name = self._resolve_steam_name_from_appid(normalized_appid) if normalized_appid else None
        chosen = frontend_name or appid_name or ""
        result = {
            "name": chosen,
            "process": "",
            "source": "steam" if chosen else "none",
            "appid": normalized_appid,
            "pid": 0,
            "confidence": 1.0 if frontend_name else (0.95 if appid_name else 0.0),
            "detector_source": "router" if frontend_name else ("app_registry" if appid_name else "none"),
        }

        generic = re.sub(r"[^a-z0-9]+", " ", (chosen or "").casefold()).strip()
        generic_apps = {
            "retroarch", "dolphin", "dolphin emu", "dolphin emulator", "pcsx2", "rpcs3", "cemu",
            "yuzu", "suyu", "ryujinx", "duckstation", "xemu", "mgba", "melonds",
            "citra", "ppsspp", "heroic", "heroic games launcher", "lutris", "bottles",
        }
        is_generic_app = generic in generic_apps or generic.endswith(" emulator")
        # A resolved Steam/shortcut display name is authoritative. Process scans
        # are reserved for raw launches and generic emulator/launcher shortcuts.
        needs_sniff = not chosen or is_generic_app
        sniffed = None
        if needs_sniff:
            try:
                sniffed = await asyncio.to_thread(self._sniff_processes, process_hint)
            except Exception:
                _log_traceback("detect_game:sniff")

        if sniffed:
            result["process"] = sniffed.get("process", "")
            result["pid"] = sniffed.get("pid", 0)
            if not chosen or (
                is_generic_app
                and sniffed.get("source") in {"emulator", "emulator_window", "known", "focused", "windows_exe"}
            ):
                result["name"] = sniffed.get("name", chosen)
                result["source"] = "process" if not chosen else "both"
                result["confidence"] = sniffed.get("confidence", 0.7)
                result["detector_source"] = sniffed.get("source", "process")
            elif str(chosen).casefold() != str(sniffed.get("name") or "").casefold():
                result["source"] = "both"

        if is_generic_app and result.get("name") == chosen and result.get("detector_source") in {"router", "app_registry"}:
            # A launcher is not the played game and must not trigger soundtrack
            # lookup. Keep the AppID for the next poll but report no false title.
            result["name"] = ""
            result["source"] = "none"
            result["confidence"] = 0.0
        return result

    # ------------------------------------------------------------------ #
    #  dependencies                                                      #
    # ------------------------------------------------------------------ #
    def _cmd_exists(self, cmd: str) -> bool:
        return shutil.which(cmd) is not None

    def _ytdlp_state(self) -> tuple:
        """Return the version and which *successfully probed* distribution is active."""
        base = self._find_ytdlp()
        if not base:
            return False, "", ""
        code, output = self._run_ytdlp(["--version"], timeout=30)
        version = output.strip().splitlines()[0] if output.strip() else ""
        if code != 0 or not version:
            return False, "", ""
        if BIN_YTDLP_PY in base:
            source = "bundled portable zipapp"
        elif BIN_YTDLP in base:
            source = "bundled standalone"
        else:
            source = "system"
        return True, version, source

    @_safe("check_deps")
    async def check_deps(self):
        ok, ver, src = self._ytdlp_state()
        root = False
        try:
            root = os.geteuid() == 0
        except Exception:
            pass
        shm_avail = os.path.isdir("/dev/shm") and os.access("/dev/shm", os.W_OK)
        is_shm = MUSIC_DIR.startswith("/dev/shm")
        return {
            "ytdlp": ok,
            "ytdlp_version": ver,
            "ytdlp_source": src,
            "js_runtime": bool(self._find_js_runtime()),
            "js_runtime_source": self._find_js_runtime() or "",
            "ffmpeg": self._cmd_exists("ffmpeg"),
            "root": root,
            "music_dir": MUSIC_DIR,
            "is_shm": is_shm,
            "shm_available": shm_avail,
            "stream_port": getattr(self, "port", 0),
        }

    @_safe("install_ytdlp")
    async def install_ytdlp(self):
        """Verify both bundled distributions and select one that runs."""
        decky.logger.info("Checking bundled yt-dlp distributions")
        for path in (BIN_YTDLP, BIN_YTDLP_PY, BIN_QJS):
            if os.path.isfile(path):
                try:
                    os.chmod(path, 0o755)
                except OSError:
                    pass
        self._working_ytdlp = None
        self._working_js_runtime = None
        self._js_runtime_probed = False
        self._find_ytdlp(force_probe=True)
        self._find_js_runtime()
        ok, ver, source = self._ytdlp_state()
        if ok:
            return f"ok v{ver} ({source})"
        return "both bundled yt-dlp distributions failed - please reinstall the plugin"

    def _update_music_dir(self, preference: str):
        global MUSIC_DIR
        target_dir = _resolve_music_dir(preference)
        if target_dir != MUSIC_DIR:
            old_dir = MUSIC_DIR
            try:
                os.makedirs(target_dir, exist_ok=True)
                if os.path.isdir(old_dir):
                    for f in glob.glob(os.path.join(old_dir, "*")):
                        if os.path.isfile(f):
                            try:
                                shutil.move(f, os.path.join(target_dir, os.path.basename(f)))
                            except Exception:
                                pass
                MUSIC_DIR = target_dir
            except Exception as e:
                decky.logger.error(f"could not switch music dir to {target_dir}: {e}")
        else:
            os.makedirs(MUSIC_DIR, exist_ok=True)
        return MUSIC_DIR

    # ------------------------------------------------------------------ #
    #  cache management                                                  #
    # ------------------------------------------------------------------ #
    @_safe("get_cache_info")
    async def get_cache_info(self):
        shm_avail = os.path.isdir("/dev/shm") and os.access("/dev/shm", os.W_OK)
        is_shm = MUSIC_DIR.startswith("/dev/shm")
        preference = self._read_settings().get("cache_storage", "shm")
        try:
            files = glob.glob(os.path.join(MUSIC_DIR, "*"))
            total = sum(os.path.getsize(f) for f in files if os.path.isfile(f))
            return {
                "count": len(files),
                "bytes": total,
                "dir": MUSIC_DIR,
                "is_shm": is_shm,
                "shm_available": shm_avail,
                "storage_type": "shm" if is_shm else "tmp",
                "storage_label": "RAMDisk (/dev/shm)" if is_shm else "Disk (/tmp)",
                "preference": preference,
            }
        except Exception as e:
            return {
                "count": 0,
                "bytes": 0,
                "dir": MUSIC_DIR,
                "is_shm": is_shm,
                "shm_available": shm_avail,
                "storage_type": "shm" if is_shm else "tmp",
                "storage_label": "RAMDisk (/dev/shm)" if is_shm else "Disk (/tmp)",
                "preference": preference,
                "error": str(e),
            }

    @_safe("set_cache_storage")
    async def set_cache_storage(self, preference: str = "shm"):
        """Switch temporary audio cache storage between '/dev/shm' (RAMDisk)
        and '/tmp' (disk storage). Persists the user's preference."""
        preference_clean = "tmp" if str(preference).lower() == "tmp" else "shm"
        data = self._read_settings()
        data["cache_storage"] = preference_clean
        self._write_settings(data)
        self._update_music_dir(preference_clean)
        return await self.get_cache_info()

    @_safe("clear_cache")
    async def clear_cache(self):
        try:
            for f in glob.glob(os.path.join(MUSIC_DIR, "*")):
                if os.path.isfile(f):
                    os.remove(f)
            return True
        except Exception as e:
            return {"error": str(e)}

    # ------------------------------------------------------------------ #
    #  logging helpers                                                    #
    # ------------------------------------------------------------------ #
    async def get_log_file(self):
        """Return the path of the decktune log file (written to Documents/logs)."""
        return {"path": LOG_FILE, "dir": LOG_DIR}

    @_safe("fetch_logs")
    async def fetch_logs(self, n: int = 200):
        """Return the last `n` lines of the decktune log file."""
        try:
            if not os.path.isfile(LOG_FILE):
                return {"error": "no log file yet", "path": LOG_FILE}
            with open(LOG_FILE, "r", errors="replace") as f:
                lines = f.readlines()
            return {"lines": lines[-max(1, int(n)):]}
        except Exception as e:
            return {"error": str(e), "path": LOG_FILE}
