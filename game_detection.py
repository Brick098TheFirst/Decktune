"""Pure helpers for Steam/Proton/native/emulator game detection.

Steam's frontend remains the primary authority.  These helpers cover the places
where it cannot provide a name: non-Steam binary shortcuts, raw processes, and
emulators launched outside Steam.  They are separate from ``main.py`` so the
parsers and false-positive filters can be unit tested without a Deck.
"""

from __future__ import annotations

import os
import re
import struct
import zlib
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple


BINARY_EXTENSIONS = ("exe", "bin", "run", "appimage", "x86_64", "x86", "elf")

EMULATOR_NAMES = (
    "retroarch",
    "dolphin-emu",
    "dolphin-emu-qt2",
    "dolphin",
    "pcsx2",
    "pcsx2-qt",
    "rpcs3",
    "cemu",
    "yuzu",
    "suyu",
    "ryujinx",
    "duckstation",
    "xemu",
    "xenia",
    "mgba",
    "mgba-qt",
    "desmume",
    "melonds",
    "citra",
    "lime3ds",
    "ppsspp",
    "ppsspp-sdl",
    "scummvm",
    "dosbox",
    "mame",
    "mame64",
    "mednafen",
    "snes9x",
    "zsnes",
    "flycast",
    "azahar",
)

ROM_EXTENSIONS = {
    ".3ds", ".7z", ".a26", ".adf", ".bin", ".chd", ".cia", ".cdi",
    ".cue", ".d64", ".elf", ".fds", ".fig", ".gb", ".gba", ".gbc",
    ".gcz", ".gdi", ".gen", ".gg", ".img", ".iso", ".md", ".nds",
    ".n64", ".nes", ".nsp", ".pbp", ".rvz", ".sfc", ".smc", ".sms",
    ".swc", ".v64", ".wad", ".wbfs", ".wud", ".xci", ".z64", ".zip",
}

# Exact names.  Never use blanket substring matching here: entries such as
# "sh", "vi", "obs", and "steam" previously caused legitimate games like
# Shovel Knight, Civilization, Obscure, and SteamWorld to be discarded.
SKIP_EXACT = {
    "", ".", "init", "bash", "zsh", "fish", "sh", "dash", "csh", "tcsh",
    "steam", "steam.exe", "steamwebhelper", "steamservice", "steamservice.exe",
    "gameoverlayui", "gameoverlayui.exe", "gameoverlayrenderer", "steam-runtime",
    "steam-runtime-launcher-service", "steam-launch-wrapper", "reaper",
    "fossilize_replay", "pressure-vessel", "pressure-vessel-wrap", "pv-bwrap",
    "bwrap", "gamescope", "gamescopereaper", "mangoapp", "mangohud",
    "proton", "proton-waitforexitandrun", "wine", "wine64", "wineserver",
    "wine-preloader", "wine64-preloader", "winedevice.exe", "services.exe",
    "explorer.exe", "rundll32.exe", "dllhost.exe", "conhost.exe", "svchost.exe",
    "cmd.exe", "start.exe", "plugplay.exe", "rpcss.exe", "tabtip.exe",
    "crashpad_handler", "crashreportclient", "unitycrashhandler64",
    "unitycrashhandler32", "ue4-crashreportclient", "reportcrash",
    "pipewire", "pipewire-pulse", "wireplumber", "pulseaudio", "jackd",
    "plasmashell", "kwin_wayland", "kwin_x11", "xwayland", "xorg",
    "gnome-shell", "mutter", "systemd", "systemd-logind", "dbus-daemon",
    "dbus-broker", "xdg-desktop-portal", "xdg-document-portal", "polkitd",
    "networkmanager", "konsole", "kitty", "xterm", "alacritty", "foot",
    "python", "python3", "node", "nodejs", "perl", "ruby", "decky",
    "plugin_loader", "decky_loader", "flatpak", "xdg-dbus-proxy",
    "firefox", "chromium", "google-chrome", "chrome", "brave", "vivaldi",
    "discord", "vesktop", "webcord", "telegram-desktop", "signal-desktop",
    "vlc", "mpv", "obs", "obs-studio", "gimp", "inkscape", "krita",
    "libreoffice", "soffice", "lutris", "heroic", "heroicgameslauncher",
    "bottles", "dolphin",  # KDE file manager; emulator is normally dolphin-emu
}

SKIP_PREFIXES = (
    "kworker", "ksoftirqd", "migration/", "watchdog/", "rcu_", "systemd-",
    "xdg-desktop-portal-", "steamwebhelper", "steam-runtime-", "pressure-vessel-",
    "unitycrashhandler", "crashpad", "python3.", "wine-",
)

HELPER_MARKERS = (
    "launcher", "updater", "update.exe", "unins", "setup.exe", "install.exe",
    "crash", "reporter", "anticheat", "easyanticheat", "battleye", "cefprocess",
    "helper", "bootstrap", "prerequisite", "redistributable", "vcredist",
)


def basename(value: str) -> str:
    return str(value or "").replace("\\", "/").rsplit("/", 1)[-1].strip().strip('"\'')


def process_is_skipped(value: str) -> bool:
    """Conservative exact/prefix helper filter without game-breaking substrings."""
    name = basename(value).casefold()
    deleted = " (deleted)"
    if name.endswith(deleted):
        name = name[: -len(deleted)]
    if name in SKIP_EXACT:
        return True
    if any(name.startswith(prefix) for prefix in SKIP_PREFIXES):
        return True
    if name.startswith("[") and name.endswith("]"):
        return True
    if re.fullmatch(r"(?:python|node|ruby|perl)\d+(?:\.\d+)*", name):
        return True
    if name.startswith("lib") and ".so" in name:
        return True
    return False


def clean_game_name(raw: str) -> str:
    """Humanize a process/path while retaining alphanumeric sequel names."""
    value = basename(raw)
    value = re.sub(r"\s+\(deleted\)$", "", value, flags=re.I)
    if "." in value and value.rsplit(".", 1)[1].casefold() in BINARY_EXTENSIONS:
        value = value.rsplit(".", 1)[0]
    # CamelCase boundaries: UndertaleYellow -> Undertale Yellow, XCOM2 stays useful.
    value = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", value)
    value = value.replace("_", " ").replace("-", " ").replace(".", " ")
    value = re.sub(r"\s+", " ", value).strip()
    words: List[str] = []
    for word in value.split():
        if not any(ch.isalnum() for ch in word):
            continue
        if word.isupper() and len(word) <= 6:
            words.append(word)
        elif re.fullmatch(r"[A-Za-z]+\d+", word):
            prefix = re.match(r"[A-Za-z]+", word).group(0)  # type: ignore[union-attr]
            words.append(prefix.upper() + word[len(prefix):] if len(prefix) <= 4 else word.capitalize())
        else:
            words.append(word.capitalize())
    return " ".join(words)


def _strip_rom_tags(value: str) -> str:
    # Region/language/revision/dump markers are metadata, not title text.
    patterns = (
        r"\s*[\[(](?:USA|US|Europe|EU|Japan|JP|World|En(?:,[A-Za-z]{2})*|Rev(?:ision)?\s*[A-Z0-9.]+|"
        r"Disc\s*\d+|Disk\s*\d+|Side\s*[A-Z]|v?\d+(?:\.\d+)+|Proto(?:type)?|Beta|Demo|"
        r"Unl|Virtual Console|WiiWare|Switch|PS[1-5]|Xbox[^\])]*|[!bhot+]+)[\])]",
        r"\s*[\[(](?:[A-Za-z]{2}(?:,[A-Za-z]{2})+)[\])]",
    )
    previous = value
    for pattern in patterns:
        previous = re.sub(pattern, "", previous, flags=re.I)
    previous = re.sub(r"\s*[-_]\s*(?:disc|disk|cd)\s*\d+\s*$", "", previous, flags=re.I)
    return re.sub(r"\s+", " ", previous).strip(" -_")


def emulator_window_name(title: str) -> Optional[str]:
    """Extract a game title from common emulator window-title conventions."""
    raw = str(title or "").strip()
    lowered = raw.casefold()
    aliases = tuple(EMULATOR_NAMES) + ("retroarch", "quickemu")
    if not any(alias in lowered for alias in aliases):
        return None
    # Keep the side opposite an emulator/version label. Most emulators use
    # "Game | Emulator" or "Game - Emulator 1.2".
    pieces = [piece.strip() for piece in re.split(r"\s+[|–—-]\s+", raw) if piece.strip()]
    game_pieces = [
        piece for piece in pieces
        if not any(alias in piece.casefold() for alias in aliases)
        and not re.fullmatch(r"v?\d+(?:\.\d+)+(?:[-\w.]*)?", piece, flags=re.I)
    ]
    candidate = game_pieces[0] if game_pieces else ""
    candidate = re.sub(r"\s*\[[A-Z]{2,5}\d{3,}\]\s*$", "", candidate)
    candidate = _strip_rom_tags(candidate)
    cleaned = clean_game_name(candidate)
    return cleaned or None


def emulator_rom_name(command_parts: Sequence[str]) -> Optional[str]:
    """Return the ROM/game title when a known emulator command contains one."""
    lowered = [basename(part).casefold() for part in command_parts]
    command_text = " ".join(lowered)
    if not any(re.search(rf"(?:^|[^a-z0-9]){re.escape(name)}(?:$|[^a-z0-9])", command_text) for name in EMULATOR_NAMES):
        # Flatpak IDs use reverse-DNS names rather than executable basenames.
        flatpak_ids = ("org.libretro.retroarch", "org.dolphinemu", "net.pcsx2", "net.rpcs3", "org.ryujinx")
        if not any(value in command_text for value in flatpak_ids):
            return None

    # Reverse iteration generally selects the ROM after emulator/core/options.
    for raw in reversed(command_parts):
        token = str(raw or "").strip().strip('"\'')
        if not token or token.startswith("-") or token in {"@@", "%command%"}:
            continue
        # Support --exec=/path/game.iso and -image=/path/game.gdi.
        if "=" in token and token.split("=", 1)[0].lstrip("-").casefold() in {
            "exec", "execute", "image", "rom", "game", "elf", "disc",
        }:
            token = token.split("=", 1)[1].strip('"\'')
        extension = os.path.splitext(token)[1].casefold()
        path_lower = token.replace("\\", "/").casefold()
        if extension not in ROM_EXTENSIONS and not any(part in path_lower for part in ("/roms/", "/emulation/roms/")):
            continue
        title = os.path.splitext(basename(token))[0]
        title = _strip_rom_tags(title)
        cleaned = clean_game_name(title)
        if cleaned and not process_is_skipped(cleaned):
            return cleaned
    return None


def _read_cstring(data: bytes, offset: int) -> Tuple[str, int]:
    end = data.find(b"\0", offset)
    if end < 0:
        raise ValueError("unterminated VDF string")
    return data[offset:end].decode("utf-8", errors="replace"), end + 1


def parse_binary_vdf(data: bytes) -> Dict[str, Any]:
    """Parse the KeyValues1 subset used by ``shortcuts.vdf``.

    Supported value tags match Valve's shortcut format: object, string, int32,
    float32, pointer, wide string, uint64, and end. Unknown/corrupt data raises a
    value error so callers can safely ignore that one account file.
    """
    def parse_map(offset: int) -> Tuple[Dict[str, Any], int]:
        output: Dict[str, Any] = {}
        while offset < len(data):
            value_type = data[offset]
            offset += 1
            if value_type == 0x08:
                return output, offset
            key, offset = _read_cstring(data, offset)
            if value_type == 0x00:
                value, offset = parse_map(offset)
            elif value_type == 0x01:
                value, offset = _read_cstring(data, offset)
            elif value_type in (0x02, 0x03, 0x04):
                if offset + 4 > len(data):
                    raise ValueError("truncated VDF int")
                value = struct.unpack_from("<I", data, offset)[0]
                offset += 4
            elif value_type == 0x05:
                # UTF-16LE null-terminated string.
                end = offset
                while end + 1 < len(data) and data[end:end + 2] != b"\0\0":
                    end += 2
                if end + 1 >= len(data):
                    raise ValueError("unterminated VDF wide string")
                value = data[offset:end].decode("utf-16-le", errors="replace")
                offset = end + 2
            elif value_type == 0x07:
                if offset + 8 > len(data):
                    raise ValueError("truncated VDF uint64")
                value = struct.unpack_from("<Q", data, offset)[0]
                offset += 8
            else:
                raise ValueError(f"unsupported VDF type 0x{value_type:02x}")
            output[key] = value
        return output, offset

    parsed, _ = parse_map(0)
    return parsed


def shortcut_records(data: bytes) -> List[Dict[str, Any]]:
    parsed = parse_binary_vdf(data)
    root = parsed.get("shortcuts") or parsed.get("Shortcuts") or {}
    if not isinstance(root, dict):
        return []
    return [value for value in root.values() if isinstance(value, dict)]


def shortcut_appid(record: Dict[str, Any]) -> int:
    """Use Steam's stored ID (new clients), falling back to legacy CRC32."""
    for key in ("appid", "AppID", "appId"):
        if key in record:
            try:
                return int(record[key]) & 0xFFFFFFFF
            except (TypeError, ValueError):
                pass
    name = str(record.get("AppName") or record.get("appname") or "")
    exe = str(record.get("Exe") or record.get("exe") or "")
    return (zlib.crc32((exe + name).encode("utf-8", errors="replace")) | 0x80000000) & 0xFFFFFFFF


def normalize_steam_appid(value: Any) -> int:
    try:
        number = int(str(value or "0"), 10)
    except (TypeError, ValueError):
        return 0
    # A steam://rungameid value stores the shortcut appid in its high 32 bits.
    if number > 0xFFFFFFFF:
        high = (number >> 32) & 0xFFFFFFFF
        if high:
            return high
    return number & 0xFFFFFFFF


def shortcut_name_for_appid(files: Iterable[str], appid: Any) -> Optional[str]:
    wanted = normalize_steam_appid(appid)
    if not wanted:
        return None
    for path in files:
        try:
            with open(path, "rb") as handle:
                records = shortcut_records(handle.read())
        except Exception:
            continue
        for record in records:
            if shortcut_appid(record) != wanted:
                continue
            name = str(record.get("AppName") or record.get("appname") or "").strip()
            if name:
                return name
    return None


def process_candidate_score(
    *,
    known: bool = False,
    steam_name: bool = False,
    emulator_rom: bool = False,
    focused: bool = False,
    windows_exe: bool = False,
    game_path: bool = False,
    helper: bool = False,
) -> int:
    """Single documented confidence scale used by the /proc scanner."""
    score = 0
    if known:
        score += 1000
    if steam_name:
        score += 1050
    if emulator_rom:
        score += 850
    if focused:
        score += 700
    if windows_exe:
        score += 500
    if game_path:
        score += 300
    if helper:
        score -= 650
    return score
