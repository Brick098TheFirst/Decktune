# Complete OST ordering: research and implementation

This document records why DeckTune 0.3 changed its soundtrack and game-detection pipelines, which sources are authoritative for each decision, and what can and cannot be verified.

## The bug in 0.2

The previous backend effectively did this:

```python
tracks = search(f"{game_name} OST", limit)
tracks.sort(key=first_number_found_anywhere_in_title)
```

That has four independent failure modes:

1. `ytsearch` returns videos ranked by relevance, not an album.
2. A finite search limit cannot establish that every track was returned.
3. Upload titles are inconsistent; many official album tracks have no number at all.
4. The first number may be a sequel number, year, resolution, disc number, or part of the title.

Sorting those results more aggressively cannot repair missing tracks or infer the publisher's sequence. The unit being retrieved has to change from **video** to **album/playlist**.

## Source hierarchy

### 1. Official YouTube Music album

`yt-dlp` has a dedicated YouTube Music search URL extractor and selectable sections such as `#albums`. An album result points to an `MPRE...` browse ID and/or an auto-generated `OLAK5uy_...` playlist. Extracting that container with `--flat-playlist` yields all available entries in source order.

Relevant upstream code and documentation:

- yt-dlp YouTube Music search extractor and its `albums` section:
  <https://github.com/yt-dlp/yt-dlp/blob/master/yt_dlp/extractor/youtube/_search.py>
- yt-dlp playlist options (`--flat-playlist`, playlist indices):
  <https://github.com/yt-dlp/yt-dlp#general-options>
- yt-dlp output fields, including `playlist_index`:
  <https://github.com/yt-dlp/yt-dlp#output-template-and-windows-batch-files>
- YouTube Help on filtering search results by result type:
  <https://support.google.com/youtube/answer/111997>

DeckTune gives auto-generated album IDs a large candidate bonus and retains each entry's `playlist_index`. It does **not** re-sort an official album by title.

Current YouTube extraction also requires a full JavaScript engine for reliable challenge solving. DeckTune bundles QuickJS and passes it explicitly with `--js-runtimes quickjs:<path>`; both bundled yt-dlp distributions contain the corresponding EJS scripts.

- yt-dlp external JavaScript setup guide:
  <https://github.com/yt-dlp/yt-dlp/wiki/EJS>
- QuickJS upstream and MIT license:
  <https://github.com/bellard/quickjs>

### 2. Official release relation / artist album

MusicBrainz release relationships can contain the artist's Bandcamp, YouTube, or SoundCloud album URL. When present, DeckTune gives that relation priority and lets yt-dlp extract the album container.

MusicBrainz API reference:

- Web service overview and lookup/search/browse forms:
  <https://musicbrainz.org/doc/MusicBrainz_API>
- Release includes (`recordings`, `artist-credits`, `url-rels`):
  <https://musicbrainz.org/doc/MusicBrainz_API#Lookups>
- Rate limiting and required meaningful User-Agent:
  <https://musicbrainz.org/doc/MusicBrainz_API/Rate_Limiting>

DeckTune identifies itself as `DeckTune/0.3`, serializes requests globally, waits at least 1.05 seconds between MusicBrainz calls, and caches the result.

### 3. High-confidence YouTube playlist

Normal YouTube supports a playlist-only search filter. DeckTune searches both `"<game> original soundtrack"` and `"<game> complete OST"`, deduplicates playlist IDs, and scores candidates using:

- coverage of all meaningful game-title tokens;
- title similarity after removing generic soundtrack words;
- `original game soundtrack`, `official soundtrack`, or `OST` markers;
- official YouTube Music/Topic signals;
- track count and agreement with an independent expected count;
- penalties for covers, remixes, piano/orchestral/lo-fi arrangements, extended tracks, ambience, live albums, B-sides, DLC, and unrelated bonus collections.

A playlist is opened only after this cheap discovery score, and no more than the eight best candidates are expanded. This prevents a broad search from downloading metadata for dozens of low-quality fan playlists.

### 4. MusicBrainz order repair

For an official digital MusicBrainz release, DeckTune obtains every medium and track in `(medium.position, track.position)` order. It matches source tracks using normalized title similarity plus duration agreement.

- Official YouTube Music albums keep source order; MusicBrainz verifies count and enriches positions.
- Non-official playlists are reordered only if at least 72% of the reference (and at least five tracks, or the whole smaller release) match.
- A weak fuzzy match is never allowed to scramble a source playlist.
- Extra unmatched fan-playlist entries are dropped once at least 90% of the canonical release is identified.

### 5. Missing-entry repair

If a reference track is absent/private/deleted, DeckTune searches that exact game/title in batches of twenty `ytsearch5` inputs. The best candidate must meet a title/duration threshold and is placed at the reference's disc/track position. Remix/cover/extended markers lower its score.

This is deliberately a repair step, not the primary strategy: resolving one album container is faster, less likely to trigger throttling, and more accurate than issuing one search per song.

### 6. Explicit estimated fallback

If there is neither an album container nor an independent release track list, DeckTune may return numbered uploads. This path:

- accepts leading track syntax and explicit disc/track syntax;
- removes the game name before parsing, so `Persona 5` is not track 5;
- rejects four-digit years;
- sorts numerically and naturally;
- reports `ordering=track_number_estimate`, `complete=false`, and `verified_by=none`.

The UI never labels this result complete.

## Completeness semantics

`complete=true` has a narrow, testable meaning:

- all tracks in the selected MusicBrainz reference were matched; or
- when no independent reference exists, every entry reported by the selected source playlist is available.

The result also includes:

- `expected_tracks`
- `available_tracks`
- `missing_tracks`
- `unavailable_tracks`
- `source` and `source_url`
- `ordering`
- `verified_by`
- a human-readable `message`

This avoids the old behavior of displaying 15 or 40 search hits as though they were a complete OST.

## Game detection research

### Steam frontend authority

Decky's `Router` exposes `MainRunningApp` and `RunningApps`:

- Router interface:
  <https://github.com/SteamDeckHomebrew/decky-frontend-lib/blob/main/src/modules/Router.ts>

`MainRunningApp` is the foreground authority. `RunningApps` is treated only as membership, not launch order; Steam moves entries as focus changes and its overview store may temporarily omit a newly launched app.

Steam lifetime notifications provide `unAppID`, `nInstanceID`, and `bRunning`, but `unAppID` may be `0` for non-Steam shortcuts:

- GameSessions types:
  <https://github.com/SteamDeckHomebrew/decky-frontend-lib/blob/main/src/globals/steam-client/GameSessions.ts>

The hook therefore retries 250 ms and 1.5 seconds after a start event, allowing `MainRunningApp` and `collectionStore` to hydrate. It also keeps the last valid reading for eight seconds during transient empty-store windows, except after an explicit stop event.

### Steam manifests and libraries

Installed Steam apps have an `appmanifest_<appid>.acf`; `libraryfolders.vdf` identifies additional libraries. DeckTune resolves all detected libraries rather than assuming the internal drive:

- ArchWiki Steam directory structure:
  <https://wiki.archlinux.org/title/Steam#Directory_structure>

### Non-Steam shortcuts

Modern Steam clients store a generated 32-bit `appid` in binary `userdata/<id>/config/shortcuts.vdf`; older entries can be identified with the legacy CRC32 of `Exe + AppName`, high bit set. DeckTune includes a bounded KeyValues1 binary parser for object/string/int/wide-string/uint64 values and supports both forms.

- Valve Developer Community shortcut format:
  <https://developer.valvesoftware.com/wiki/Steam_Library_Shortcuts>
- Binary VDF format implementation reference:
  <https://github.com/Corecii/steam-binary-vdf-ts>

### Proton and gamescope

Proton processes commonly inherit `SteamAppId`, `SteamGameId`, and/or `STEAM_COMPAT_APP_ID`; their paths may also contain `steamapps/compatdata/<appid>`. DeckTune checks all nonzero values rather than stopping at the first `0`.

Gamescope exposes focused app/window information, but non-Steam Flatpak launches have had ancestry/AppID edge cases. This is why DeckTune does not rely on a single process-parent trick:

- gamescope non-Steam Flatpak AppID issue:
  <https://github.com/ValveSoftware/gamescope/issues/484>
- gamescope base-layer property usage:
  <https://github.com/ValveSoftware/gamescope>

### Emulators and raw processes

Steam ROM Manager and emulator launches generally pass the ROM path as a command argument. DeckTune recognizes common emulators and ROM extensions, removes region/revision/disc dump tags, and uses the ROM filename as the game title. If a user opens an emulator first and selects a ROM later, an X11/gamescope active-window fallback parses conventions such as `Game | Dolphin` and `Game - RetroArch`.

Raw `/proc` evidence is scored instead of accepted in directory order:

1. Steam app registry/environment/path;
2. curated exact game mapping;
3. emulator + ROM path;
4. Steam focus hint;
5. Wine `.exe` token;
6. native executable in a conventional game directory.

Process start time breaks equal-confidence ties. Infrastructure filtering is exact/prefix-based. The former substring approach was invalid because a skip entry such as `sh` matched every executable containing those letters.

## Tests

`pnpm test` runs Python unit tests and strict TypeScript checking. The fixtures cover:

- complete container extraction and explicit no-limit behavior;
- source `playlist_index` overriding misleading title numbers;
- MusicBrainz reordering of a scrambled fan playlist;
- JSON followed by warnings/errors;
- candidate scoring and numeric fallback parsing;
- modern stored and legacy CRC Steam shortcut IDs;
- 64-bit `steam://rungameid` normalization;
- Dolphin and RetroArch ROM extraction;
- the old `sh`/`vi`/`obs`/`steam` substring false positives;
- generic emulator-name replacement;
- filesystem-safe non-YouTube cache keys.

## Irreducible external limits

A local plugin cannot guarantee data that no public source exposes. Private/deleted/geoblocked tracks, a soundtrack never released online, an inaccurately named raw binary, or a network outage remain external constraints. DeckTune's contract is to preserve authoritative order when available and to surface uncertainty rather than silently claiming success.
