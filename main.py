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
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, unquote
from typing import Optional, Dict, Any, List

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
            self.DECKY_PLUGIN_RUNTIME_DIR = os.path.join(tempfile.gettempdir(), "decktune-runtime")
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
BIN_YTDLP = os.path.join(BIN_DIR, "yt-dlp")

# The audio cache lives in a *temporary* (OS scratch) folder by design so that
# a reboot / `decky clean` can reclaim space.  Playlists store track *metadata*
# so nothing is lost when the audio cache is cleared.
MUSIC_DIR = os.environ.get("DECKTUNE_MUSIC_DIR") or os.path.join(tempfile.gettempdir(), "decktune-music")
os.makedirs(MUSIC_DIR, exist_ok=True)

SETTINGS_FILE = os.path.join(decky.DECKY_PLUGIN_SETTINGS_DIR, "decktune.json")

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
        # load persisted playlists
        try:
            self.playlists = self._read_settings().get("playlists", {})
            self.favorites = self._read_settings().get("favorites", [])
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
    def _track_sort_key(track: dict) -> tuple:
        """Sort OST tracks by the first number found in the title (e.g. 01, 1., 071)."""
        title = (track.get("title") or "").lower()
        # Look for a leading/embedded number like "01", "071", "1.", "02 - ..."
        m = re.search(r"(?:^|\s|[-_:])(\d{1,3})(?:\.|\s|[-_:]|$)", title)
        if m:
            num = int(m.group(1))
            # Prefer shorter titles (exact matches) and lower numbers
            return (num, 0)
        # If no number found, prefer titles that contain "ost" / "soundtrack"
        if "ost" in title or "soundtrack" in title or "theme" in title:
            return (9999, 1)
        return (99999, 2)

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
        return {
            "id": e.get("id"),
            "title": e.get("title") or "Unknown",
            "uploader": e.get("uploader") or e.get("channel") or "Unknown Artist",
            "channel_id": e.get("channel_id") or e.get("uploader_id") or "",
            "duration": e.get("duration") or 0,
            "thumbnail": e.get("thumbnail") or "",
            "webpage_url": e.get("webpage_url") or "",
            "url": e.get("webpage_url") or (f"https://www.youtube.com/watch?v={e.get('id')}" if e.get("id") else ""),
            "type": "song",
        }

    # ------------------------------------------------------------------ #
    #  yt-dlp (subprocess-isolated)                                      #
    # ------------------------------------------------------------------ #
    def _find_ytdlp(self):
        """Return the executable+args to run yt-dlp, or None. Priority:
        1) our bundled self-contained binary (bin/yt-dlp)
        2) a system `yt-dlp` on PATH"""
        if os.path.isfile(BIN_YTDLP):
            return [BIN_YTDLP]
        sysbin = shutil.which("yt-dlp")
        if sysbin:
            return [sysbin]
        return None

    def _run_ytdlp(self, args, timeout=180, cwd=None):
        """Run yt-dlp as a subprocess, always returning (exit_code, stdout_str).
        Never raises — a yt-dlp failure is captured, not propagated to the plugin."""
        import subprocess
        base = self._find_ytdlp()
        if not base:
            return (2, "yt-dlp not found")
        env = dict(os.environ)
        try:
            r = subprocess.run(
                base + args,
                capture_output=True,
                timeout=timeout,
                cwd=cwd,
                env=env,
            )
            out = (r.stdout or b"").decode("utf-8", errors="replace")
            err = (r.stderr or b"").decode("utf-8", errors="replace")
            combined = out + ("\n" + err if err else "")
            # yt-dlp is a child process; its own traceback (e.g. a broken ssl)
            # is NOT caught by _safe(). Persist the full result, including the
            # exact command, so failures are diagnosable from the log file.
            _file_log(
                "[yt-dlp] exit=%s command=%r\n%s"
                % (r.returncode, base + args, combined.rstrip())
            )
            return (r.returncode, combined)
        except Exception as e:
            msg = f"yt-dlp launch failed: {type(e).__name__}: {e}"
            _file_log(f"[yt-dlp] {msg}\n{traceback.format_exc()}")
            return (1, msg)

    def _search_json(self, query: str, limit: int):
        """Run a flat search and return parsed JSON, or None on failure."""
        code, text = self._run_ytdlp([
            "--dump-single-json", "--flat-playlist", "--no-warnings",
            "--skip-download", f"ytsearch{limit}:{query}",
        ], timeout=120)
        if code != 0:
            decky.logger.warn(f"yt-dlp search failed ({code}): {text[-200:]}")
            return None
        try:
            # strip the trailing progress line(s) yt-dlp may emit, then parse JSON
            start = text.find("{")
            if start < 0:
                return None
            return json.loads(text[start:])
        except Exception as e:
            decky.logger.error(f"parse search json: {e}")
            return None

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
        try:
            start = text.find("{")
            if start >= 0:
                info = json.loads(text[start:])
                uploader = info.get("uploader") or info.get("channel") or ""
                title = info.get("title") or ""
        except Exception:
            pass
        if not uploader and not title:
            return []
        return await self.search(f"{uploader} {title}", limit)

    @_safe("get_ost_for_game")
    async def get_ost_for_game(self, game_name: str, limit: int = 15):
        """Search for a game's original soundtrack. Returns tracks sorted by
        track number so 01 comes before 071."""
        tracks = await self.search(f"{game_name} OST", limit)
        tracks.sort(key=self._track_sort_key)
        return tracks

    @_safe("get_songs_for_game")
    async def get_songs_for_game(self, game_name: str, limit: int = 15):
        """Fallback: search for songs related to / from the game. Sorted by number."""
        tracks = await self.search(f"{game_name} soundtrack", limit)
        tracks.sort(key=self._track_sort_key)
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
        tid = track.get("id") or track.get("webpage_url")
        if not tid:
            failed["error"] = "no track id"
            return failed
        url = track.get("webpage_url") or (f"https://www.youtube.com/watch?v={tid}")
        # match cached file
        for f in glob.glob(os.path.join(MUSIC_DIR, f"{tid}.*")):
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
                "-o", os.path.join(MUSIC_DIR, f"{tid}.%(ext)s"),
                url,
            ], timeout=300)
            if code != 0:
                decky.logger.error(f"download failed: {text[-300:]}")
                failed["error"] = text[-200:]
                return failed
            # find the produced file
            for f in glob.glob(os.path.join(MUSIC_DIR, f"{tid}.*")):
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
        # "undertaleyellow.exe" -> "Undertale Yellow"
        # "BeamNG.drive.exe" -> "Beamng Drive"
        # Automatically works for any process name.
        base = raw.rsplit("/", 1)[-1]
        base = base.rsplit("\\", 1)[-1]
        # Strip common binary extensions (only the very last one)
        known_exts = ("exe", "dll", "bat", "cmd", "sh", "py", "run", "appimage")
        if "." in base:
            ext = base.rsplit(".", 1)[1].lower()
            if ext in known_exts:
                base = base.rsplit(".", 1)[0]
        # Replace underscores, dashes, and dots with spaces for word splitting
        base = base.replace("_", " ").replace("-", " ").replace(".", " ").strip()
        # Capitalize each word, filter out empty strings
        words = [w.capitalize() for w in base.split() if w and w.isalpha() or w.isdigit()]
        # Filter out pure digits by themselves unless they are part of a larger word?
        # Just keep everything that isn't pure whitespace
        words = [w for w in words if w]
        return " ".join(words)

    # Processes that are never games — filter these out hard so we don't report
    # Steam/webkit/wine/desktop helpers as the "current game".
    _SKIP_PROC = (
        "steam", "steamwebhelper", "steamwebw", "gameoverlayui", "gameoverlay",
        "crashhandler", "crashreporter", "unitycrashhandler", "reaper",
        "wineserver", "winedevice", "services.exe", "explorer.exe", "rundll32",
        "rpcrt4", "plugplay", "start.exe", "winemenubuilder", "mscorsvw",
        "dllhost", "conhost", "taskhostw", "sihost", "fontdrvhost", "dwm",
        "plasmashell", "kwin", "xdg-desktop", "kded", "dbus", "systemd",
        "NetworkManager", "Xorg", "weston", "gamescope", "plasmashell",
        "spectacle", "kitty", "konsole", "bash", "zsh", "fish", "python3",
        "decky", "plugin_loader", "kdeconnect", "ssh", "sshd", "gvfs",
    )

    def _sniff_processes(self) -> Optional[str]:
        """Best-effort: scan /proc for running .exe / game processes. Reads both
        `comm` (truncated to 15 chars by the kernel) and `cmdline` (full path)
        so names like undertaleyellow.exe are resolved correctly. This is a
        fallback for games launched entirely outside Steam; the frontend uses
        Steam's own API for the common case."""
        if not os.path.isdir("/proc"):
            return None
        import re as _re
        known_hits: List[str] = []
        exe_hits: List[str] = []
        for pid in os.listdir("/proc"):
            if not pid.isdigit():
                continue
            comm = ""
            try:
                with open(f"/proc/{pid}/comm", "r") as f:
                    comm = f.read().strip()
            except Exception:
                pass
            cmdline = ""
            try:
                with open(f"/proc/{pid}/cmdline", "rb") as f:
                    parts = f.read().split(b"\0")
                cmdline = " ".join(p.decode(errors="ignore") for p in parts if p)
            except Exception:
                pass

            low_comm = comm.lower()
            low_cmd = cmdline.lower()
            combined_low = low_comm + " " + low_cmd

            exe_link = ""
            try:
                exe_link = os.readlink(f"/proc/{pid}/exe")
            except Exception:
                pass
            low_exe = (exe_link or "").lower()

            # skip known system/launcher processes (check comm, cmdline, and exe link)
            skip = any(s in low_comm for s in self._SKIP_PROC)
            skip = skip or any(s in low_cmd for s in self._SKIP_PROC)
            skip = skip or any(s in low_exe for s in self._SKIP_PROC)
            if skip:
                continue

            # 1) exact known-game match (highest confidence) — check all sources
            matched_known = None
            for key, name in self._KNOWN_GAMES.items():
                if key in low_comm or key in low_cmd or key in low_exe:
                    matched_known = name
                    break
            if matched_known:
                known_hits.append(matched_known)
                continue

            # Helper to extract basename from path
            def basename_from(path_str: str) -> str:
                return path_str.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]

            # 2) .exe heuristic — check cmdline and exe link for any .exe
            for source_token in (low_cmd, low_exe, low_comm):
                if not source_token:
                    continue
                # Look for any word ending in .exe (broader regex)
                for m in _re.finditer(r"([a-z0-9_\- .]+\.exe)", source_token):
                    raw_exe = m.group(1)
                    # Skip steam / overlay / crash helpers
                    if any(b in raw_exe for b in ("steam", "gameoverlay", "crash", "unitycrash", "wine", "dll", "service")):
                        continue
                    cleaned = self._clean_name(raw_exe)
                    if cleaned and cleaned.lower() not in ("steam", "gameoverlay"):
                        exe_hits.append(cleaned)
                        # Prefer the basename from the actual exe link
                        break
                else:
                    continue
                break

        # Prefer a known mapped game; then the most specific .exe hit; then any non-system binary basename.
        if known_hits:
            return known_hits[0]
        if exe_hits:
            return exe_hits[0]
        # 3) Fallback: any non-system binary basename from exe link
        basename_hits: List[str] = []
        for pid in os.listdir("/proc"):
            if not pid.isdigit():
                continue
            try:
                link = os.readlink(f"/proc/{pid}/exe")
                basename = link.rsplit("/", 1)[-1] if "/" in link else link
                basename = basename.lower()
                if basename in ("", ".") or basename.startswith("lib"):
                    continue
                skip = any(s == basename or s in basename for s in self._SKIP_PROC)
                skip = skip or basename.startswith("wine") or basename == "gameoverlayui"
                if skip:
                    continue
                cleaned = self._clean_name(basename)
                if cleaned and cleaned.lower() not in ("steam", "gameoverlay", "python3"):
                    basename_hits.append(cleaned)
            except Exception:
                pass
        # Return first unique basename hit
        seen = []
        for b in basename_hits:
            if b not in seen:
                seen.append(b)
                return b
        return None

    @_safe("detect_game")
    async def detect_game(self, steam_name: str = ""):
        """Combine the Steam-side game name (from front-end) with process sniffing
        for raw non-Steam games. Returns a dict describing what was found."""
        steam_name = (steam_name or "").strip()
        snubbed = self._sniff_processes()
        result = {"name": "", "process": "", "source": "none"}
        if snubbed:
            result["name"] = snubbed
            result["process"] = snubbed
            result["source"] = "process"
        if steam_name and (not result["name"] or result["name"] != steam_name):
            result["name"] = steam_name
            result["source"] = "steam" if result["source"] != "process" else "both"
        return result

    # ------------------------------------------------------------------ #
    #  dependencies                                                      #
    # ------------------------------------------------------------------ #
    def _cmd_exists(self, cmd: str) -> bool:
        return shutil.which(cmd) is not None

    @staticmethod
    def _ytdlp_state() -> tuple:
        """Return (installed: bool, version: str, source: str) by running the
        standalone binary. This proves it actually executes, not just imports."""
        try:
            import subprocess
            base = [BIN_YTDLP] if os.path.isfile(BIN_YTDLP) else (["yt-dlp"] if shutil.which("yt-dlp") else None)
            if not base:
                return False, "", ""
            r = subprocess.run(base + ["--version"], capture_output=True, timeout=30)
            ver = (r.stdout or b"").decode("utf-8", errors="replace").strip()
            if not ver:
                ver = (r.stderr or b"").decode("utf-8", errors="replace").strip()
            if ver:
                return True, ver.splitlines()[0], "bundled" if os.path.isfile(BIN_YTDLP) else "system"
        except Exception:
            pass
        return False, "", ""

    @_safe("check_deps")
    async def check_deps(self):
        ok, ver, src = self._ytdlp_state()
        root = False
        try:
            root = os.geteuid() == 0
        except Exception:
            pass
        return {
            "ytdlp": ok,
            "ytdlp_version": ver,
            "ytdlp_source": src,
            "ffmpeg": self._cmd_exists("ffmpeg"),
            "root": root,
            "music_dir": MUSIC_DIR,
            "stream_port": getattr(self, "port", 0),
        }

    @_safe("install_ytdlp")
    async def install_ytdlp(self):
        """Check the bundled self-contained yt-dlp binary. It can't be rebuilt
        offline (it's a compiled PyInstaller binary), so this just verifies it
        runs and reports its version. Never raises."""
        decky.logger.info("Checking bundled yt-dlp binary")
        ok, ver, _ = self._ytdlp_state()
        if ok:
            return f"ok v{ver}"
        # try to ensure it's executable at least
        if os.path.isfile(BIN_YTDLP):
            try:
                os.chmod(BIN_YTDLP, 0o755)
                ok, ver, _ = self._ytdlp_state()
                if ok:
                    return f"ok v{ver} (after chmod)"
            except OSError:
                pass
        return "bundled yt-dlp binary missing/corrupt - please reinstall the plugin"

    # ------------------------------------------------------------------ #
    #  cache management                                                  #
    # ------------------------------------------------------------------ #
    @_safe("get_cache_info")
    async def get_cache_info(self):
        try:
            files = glob.glob(os.path.join(MUSIC_DIR, "*"))
            total = sum(os.path.getsize(f) for f in files if os.path.isfile(f))
            return {"count": len(files), "bytes": total, "dir": MUSIC_DIR}
        except Exception as e:
            return {"count": 0, "bytes": 0, "dir": MUSIC_DIR, "error": str(e)}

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
