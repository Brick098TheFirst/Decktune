0.3

# DeckTune

**A game-aware music player for Steam Deck**

DeckTune is a [Decky Loader](https://github.com/SteamDeckHomebrew/decky-loader) plugin that searches and plays audio with `yt-dlp`. It can identify the game in the foreground and resolve that game's full soundtrack as an album—not as a relevance-ranked list of unrelated search results.

## Features

### Music playback

- Search songs, artists, and albums
- Stream audio through a local, range-enabled cache server
- Zero SSD wear by default: temporary audio cache uses `/dev/shm` (shared memory RAMDisk standard on Linux) so audio is kept in RAM, automatically wiped on reboot, and causes no SSD write operations (switchable to `/tmp` disk storage in Settings)
- Dedicated Now Playing screen, queue, shuffle, repeat, and volume controls
- No video rendering; only the selected media's audio is played

### Library

- Create and manage playlists
- Save favourite songs
- Keep library metadata when the temporary audio cache is cleared

### Complete, ordered game soundtracks

Version 0.3 replaces the old `ytsearch + sort the first number in the title` behavior. That approach could only return a small relevance-ranked sample and could never establish album order.

DeckTune now:

1. Searches YouTube Music's **Albums** section and YouTube's **Playlists** result type.
2. Scores candidates and strongly prefers official, auto-generated album playlists.
3. Opens the selected album/playlist and extracts **every available entry** (`limit=0` means no truncation).
4. Uses the source `playlist_index` as the order instead of sorting video titles.
5. Looks up an official digital release on MusicBrainz when available, respecting its API identification and one-request-per-second policy.
6. Uses that release to verify track count, identify unavailable entries, and repair the order of non-official playlists.
7. Searches individual official track titles only when an album entry is missing.
8. Labels the final numeric-title fallback as estimated rather than pretending it is verified.
9. Caches resolved soundtrack metadata for seven days and offers a **Refresh** button.

The Games screen displays the source, ordering method, expected/available count, missing tracks, and whether completeness was independently verified. See [`docs/OST-ORDERING.md`](docs/OST-ORDERING.md) for the design and research references.

### Layered game detection

DeckTune checks several independent signals, in confidence order:

- `Router.MainRunningApp` / `SteamUIStore.MainRunningApp` for the foreground Steam game
- Steam lifetime notifications, with delayed retries for asynchronous store hydration
- The notified AppID resolved through `collectionStore`
- `Router.RunningApps` only when its membership is unambiguous (it is not treated as launch order)
- Steam focus-change executable hints
- Installed `appmanifest_*.acf` files across all Steam libraries
- Modern and legacy non-Steam entries in binary `shortcuts.vdf`
- Proton environment variables and `steamapps/compatdata` paths
- Known emulator command lines/ROM paths, plus emulator window titles when a ROM was selected after launch (RetroArch, Dolphin, PCSX2, RPCS3, Cemu, Ryujinx, DuckStation, and others)
- Scored `/proc` evidence for raw Wine and native Linux launches

Broad substring process filtering was removed because short helper names such as `sh`, `vi`, `obs`, and `steam` incorrectly rejected real games such as Shovel Knight, Civilization, Obscure, and SteamWorld.

## Reliability

- Temporary audio files default to `/dev/shm` (shared memory RAMDisk) instead of `/tmp`, acting as a RAM disk so streaming audio avoids SSD wear and files are wiped per reboot or when cleared.
- Two yt-dlp distributions are bundled. DeckTune probes the self-contained executable first and falls back to the official portable Python zipapp when the executable is incompatible with a system's glibc.
- A small bundled QuickJS runtime is passed explicitly to yt-dlp's EJS solver; current YouTube increasingly requires a real JavaScript engine for complete format extraction.
- Extractor output is parsed as complete JSON documents even when diagnostics follow it.
- Untrusted extractor IDs are hashed before being used as cache filenames.
- Expensive album resolution and process scanning run off Decky's asyncio event loop.
- The automated suite covers album order, completeness, MusicBrainz reordering, malformed/trailing extractor output, emulator ROM parsing, binary Steam shortcut parsing, process false positives, safe cache paths, and frontend type checking.

No client can create metadata that does not exist or play private/deleted media. When an external catalogue or track is unavailable, DeckTune reports that explicitly instead of claiming a partial result is complete.

## Build

### Requirements

- Node.js 18 or newer
- pnpm 9 or newer
- Python 3.10 or newer for backend tests

### Install dependencies

```bash
corepack enable
pnpm install --frozen-lockfile
```

### Test

```bash
pnpm test
```

### Build the frontend

```bash
pnpm run build
```

### Create a Decky package

```bash
./package.sh
```

The installable ZIP is written to `release/`.

## Installation

1. Install Decky Loader.
2. Enable Developer Mode in Decky settings.
3. Build or download the release ZIP.
4. Install the ZIP through Decky's developer/plugin installation screen.

## Diagnostics

DeckTune writes detailed backend and yt-dlp diagnostics to:

```text
~/Documents/logs/decktune.log
```

Include that file when reporting a problem, along with the game name, whether it is Steam/non-Steam/emulated, and the soundtrack source shown in the Games screen.

## Author and license

Made by Jayden / DeckTune contributors.

DeckTune is licensed under the MIT License. See [`LICENSE`](LICENSE).
