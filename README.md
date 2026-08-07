0.2

# DeckTune

**A YouTube Music Player for Steam Deck**

DeckTune is a music player built as a **Decky Loader plugin** for Steam Deck. It searches, streams, and plays music from YouTube using **yt-dlp**.

**No videos. Just music.**

**Features**

**Music Playback**

- **Search songs, artists, and albums**
- **Stream music directly from YouTube**
- **No video playback — audio only**
- **Dedicated Now Playing screen**

**Library & Playlists**

- **Create and manage playlists**
- **Save favourite songs**
- **Quickly access your saved music**

**Game Soundtracks**

- **Automatically detects the game you are playing**
- **Loads the game's soundtrack automatically**
- **Plays tracks in the correct order**
- **Supports non-Steam games**  
Example: `undertaleyellow.exe`

**How to Compile**

**Requirements**

You need:

- **Node.js 18 or newer**
- **pnpm**

**Install pnpm**

If you do not already have pnpm installed:

`npm install -g pnpm`  

**Install Dependencies**

Navigate to the DeckTune folder and install the frontend dependencies:

`pnpm install`  

**Build the Frontend**

Compile the plugin:

`pnpm run build`  

**Create Release Package**

Generate the installable Decky plugin ZIP:

`./package.sh`  

The finished plugin will be created at:

`release/decktune-vX.Y.Z.zip`  

**Installation on Steam Deck**

**Requirements**

- **Decky Loader installed**
- **Developer Mode enabled in Decky**

**Steps**

1. Copy the release ZIP file to your Steam Deck.
2. Open Decky Loader.
3. Install the plugin from the ZIP file.
4. Reload Decky Loader.
5. Open the Quick Access Menu.
6. DeckTune will appear under the **Music** section.

**Development Notes**

DeckTune is still under active development.

Expect bugs. Possibly a lot.

If you find an issue, please include the log file when reporting it:

`Documents/logs/decktune.log`  

Providing the log file helps diagnose problems faster.

**Author**

**Made by Jayden**

**License**

DeckTune is licensed under the **MIT License**.

See the `LICENSE` file for full details.

You are free to modify and use the project as long as the original author is credited.
