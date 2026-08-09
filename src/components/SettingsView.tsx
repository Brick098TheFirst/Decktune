import { FC, useEffect, useState } from "react";
import { Focusable } from "@decky/ui";
import { DeckTuneAPI } from "../lib/api";
import { player } from "../lib/player";
import { formatBytes, FocusButton } from "./common";
import { APP_VERSION, AUTHOR_NAME } from "../lib/version";
import type { DepsInfo, CacheInfo } from "../lib/types";
import type { LastFmStatus } from "../lib/api";

export const SettingsView: FC<{ api: DeckTuneAPI }> = ({ api }) => {
  const [deps, setDeps] = useState<DepsInfo | null>(null);
  const [cache, setCache] = useState<CacheInfo | null>(null);
  const [installing, setInstalling] = useState(false);
  const [msg, setMsg] = useState("");
  const [volume, setVolume] = useState(player.getState().volume);
  const [brickClicks, setBrickClicks] = useState(0);
  const [exploding, setExploding] = useState(false);
  const [lastfm, setLastfm] = useState<LastFmStatus | null>(null);
  const [lastfmKey, setLastfmKey] = useState("");
  const [lastfmSecret, setLastfmSecret] = useState("");
  const [lastfmMsg, setLastfmMsg] = useState("");

  const onBrickClick = () => {
    const next = brickClicks + 1;
    setBrickClicks(next);
    if (next >= 5) {
      setExploding(true);
      setBrickClicks(0);
      setTimeout(() => setExploding(false), 900);
    }
  };

  const refresh = () => {
    api.checkDeps().then(setDeps).catch(() => {});
    api.getCacheInfo().then(setCache).catch(() => {});
    api.lastfmStatus().then(setLastfm).catch(() => {});
  };

  useEffect(() => {
    refresh();
  }, []);

  return (
    <div>
      <div className="dt-section">
        <h2 style={{ fontSize: 16, fontWeight: 700, margin: "0 0 10px 2px" }}>⚙️ Dependencies</h2>
        {!deps ? (
          <div className="dt-empty">Checking…</div>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            <div className="dt-pill" style={{ alignSelf: "flex-start" }}>
              {deps.ytdlp ? "🟢" : "🔴"} yt-dlp: {deps.ytdlp ? `v${deps.ytdlp_version || "?"} (${deps.ytdlp_source || "available"})` : "not found"}
            </div>
            <div className="dt-pill" style={{ alignSelf: "flex-start" }}>
              {deps.js_runtime ? "🟢" : "🟠"} YouTube JS runtime: {deps.js_runtime ? "bundled QuickJS" : "unavailable (formats may be limited)"}
            </div>
            <div className="dt-pill" style={{ alignSelf: "flex-start" }}>
              {deps.ffmpeg ? "🟢" : "⚪"} ffmpeg: {deps.ffmpeg ? "present (optional)" : "not found (optional — uses native m4a/opus)"}
            </div>
            <div className="dt-pill" style={{ alignSelf: "flex-start" }}>
              {deps.root ? "🟢" : "⚪"} root access: {deps.root ? "available" : "not available"}
            </div>
            <div className="dt-muted">
              Cache folder: {deps.music_dir}
              {deps.is_shm !== undefined && (
                <span style={{ opacity: 0.85 }}>
                  {" "}
                  ({deps.is_shm ? "⚡ RAMDisk (/dev/shm) — zero SSD wear" : "📁 Disk (/tmp)"})
                </span>
              )}
            </div>

            <FocusButton
              className="secondary"
              onClick={async () => {
                setInstalling(true);
                setMsg("Verifying bundled media tools…");
                try {
                  const r = await api.installYtdlp();
                  setMsg(String(r).startsWith("ok ") ? `✅ ${String(r)}. Reload the plugin.` : String(r));
                } catch (e: any) {
                  setMsg("Install failed: " + (e?.message || e));
                } finally {
                  setInstalling(false);
                  refresh();
                }
              }}
            >
              {installing ? <span className="dt-spin" /> : "Verify bundled media tools"}
            </FocusButton>
            {msg && <div className="dt-muted" style={{ marginTop: 6, whiteSpace: "pre-wrap" }}>{msg}</div>}
          </div>
        )}
      </div>

      <div className="dt-section">
        <h2 style={{ fontSize: 16, fontWeight: 700, margin: "0 0 10px 2px" }}>🔊 Volume</h2>
        <input
          type="range"
          min={0}
          max={1}
          step={0.01}
          value={volume}
          style={{ width: "100%" }}
          onChange={(e) => {
            const v = parseFloat(e.target.value);
            setVolume(v);
            player.setVolume(v);
          }}
        />
        <div className="dt-muted">{Math.round(volume * 100)}%</div>
      </div>

      <div className="dt-section">
        <h2 style={{ fontSize: 16, fontWeight: 700, margin: "0 0 10px 2px" }}>📻 Last.fm scrobbling</h2>
        {lastfm?.connected ? (
          <>
            <div className="dt-pill" style={{ alignSelf: "flex-start", marginBottom: 8 }}>🟢 Connected as {lastfm.username || "Last.fm user"}</div>
            <div className="dt-muted" style={{ marginBottom: 8 }}>DeckTune sends Now Playing when audio starts and scrobbles a track after half its duration (up to four minutes).</div>
            <FocusButton className="secondary" onClick={async () => { await api.lastfmDisconnect(); setLastfmMsg("Disconnected from Last.fm."); refresh(); }}>Disconnect Last.fm</FocusButton>
          </>
        ) : (
          <>
            <div className="dt-muted" style={{ marginBottom: 8 }}>Send your DeckTune listening history to Last.fm. Create a free API application at last.fm/api/account/create, then enter its key and shared secret. They stay only on this Steam Deck.</div>
            {!lastfm?.configured && <div style={{ display: "flex", flexDirection: "column", gap: 7, marginBottom: 8 }}>
              <input aria-label="Last.fm API key" placeholder="Last.fm API key" value={lastfmKey} onChange={(e) => setLastfmKey(e.target.value)} />
              <input aria-label="Last.fm shared secret" placeholder="Last.fm shared secret" type="password" value={lastfmSecret} onChange={(e) => setLastfmSecret(e.target.value)} />
              <FocusButton className="secondary" onClick={async () => { const r = await api.lastfmConfigure(lastfmKey, lastfmSecret); setLastfmMsg(r.error || "API credentials saved. Choose Connect Last.fm next."); refresh(); }}>Save API credentials</FocusButton>
            </div>}
            {lastfm?.configured && <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              <FocusButton className="secondary" onClick={async () => { const r = await api.lastfmBeginAuth(); if (r.error || !r.url) { setLastfmMsg(r.error || "Could not start authorisation."); return; } setLastfmMsg(`Open this URL in a browser, sign in and approve DeckTune:\n${r.url}\nThen choose Finish connection.`); }}>Connect Last.fm</FocusButton>
              <FocusButton className="secondary" onClick={async () => { const r = await api.lastfmFinishAuth(); setLastfmMsg(r.error || (r.ok ? `Connected as ${r.username || "your Last.fm account"}.` : "Could not finish connection.")); refresh(); }}>Finish connection</FocusButton>
            </div>}
          </>
        )}
        {lastfmMsg && <div className="dt-muted" style={{ marginTop: 8, whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{lastfmMsg}</div>}
      </div>

      <div className="dt-section">
        <h2 style={{ fontSize: 16, fontWeight: 700, margin: "0 0 10px 2px" }}>📄 Logs</h2>
        <div className="dt-muted" style={{ marginBottom: 8 }}>
          DeckTune writes a log (with full error tracebacks) to your Documents/logs folder so
          problems are easy to find.
        </div>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 8 }}>
          <FocusButton
            className="secondary"
            onClick={async () => {
              const info = await api.getLogFile();
              setMsg(`Log file: ${info.path}`);
            }}
          >
            Show log path
          </FocusButton>
          <FocusButton
            className="secondary"
            onClick={async () => {
              const r = await api.fetchLogs(60);
              if (r.error) {
                setMsg(`No log yet: ${r.error}`);
              } else {
                setMsg((r.lines || []).join(""));
              }
            }}
          >
            View last log lines
          </FocusButton>
        </div>
      </div>

      <div className="dt-section">
        <h2 style={{ fontSize: 16, fontWeight: 700, margin: "0 0 10px 2px" }}>🗑️ Temp audio cache</h2>
        {cache && (
          <div style={{ marginBottom: 10, display: "flex", flexDirection: "column", gap: 6 }}>
            <div className="dt-muted">
              {cache.count} cached files · {formatBytes(cache.bytes)}
              {cache.storage_label ? ` · ${cache.storage_label}` : ""}
            </div>
            <div className="dt-muted" style={{ fontSize: 11, lineHeight: "1.4" }}>
              {cache.is_shm ? (
                "⚡ Using /dev/shm (Linux shared memory RAMDisk): Audio files are kept in RAM, adding zero write operations to your SSD storage and wiping automatically per reboot."
              ) : (
                "📁 Using /tmp disk storage: Audio files are stored temporarily on disk. Switch to /dev/shm (RAMDisk) to avoid SSD write operations."
              )}
            </div>
          </div>
        )}
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 8 }}>
          <FocusButton
            className="secondary"
            onClick={async () => {
              await api.clearCache();
              refresh();
            }}
          >
            Clear downloaded audio
          </FocusButton>
          {cache && cache.shm_available !== false && (
            <FocusButton
              className="secondary"
              onClick={async () => {
                const nextPref = cache.is_shm ? "tmp" : "shm";
                await api.setCacheStorage(nextPref);
                refresh();
              }}
            >
              {cache.is_shm ? "Switch to Disk (/tmp)" : "Switch to RAMDisk (/dev/shm)"}
            </FocusButton>
          )}
        </div>
        <div className="dt-muted" style={{ marginTop: 8 }}>
          Your playlists & favorites are kept separately in plugin settings and won't be lost when clearing the audio cache or rebooting.
        </div>
      </div>

      {/* credit + version footer with easter egg */}
      <div style={{ position: "relative", padding: "12px 8px 20px", textAlign: "center" }}>
        {exploding && (
          <div className="dt-boom">
            <span className="dt-boom-p1" style={{ left: "42%" }}>✦</span>
            <span className="dt-boom-p1" style={{ right: "42%" }}>✦</span>
            <span className="dt-boom-p2" style={{ left: "36%" }}>✧</span>
            <span className="dt-boom-p2" style={{ right: "36%" }}>✧</span>
            <span className="dt-boom-p3" style={{ left: "48%" }}>⚡</span>
            <span className="dt-boom-p3" style={{ right: "46%" }}>⚡</span>
          </div>
        )}
        <Focusable
          className="dt-muted dt-credit"
          onActivate={onBrickClick}
          onClick={onBrickClick}
          focusClassName="dt-focused"
        >
          Made by {AUTHOR_NAME}
        </Focusable>
        <div className="dt-muted" style={{ marginTop: 2 }}>
          DeckTune v{APP_VERSION}
        </div>
        <div className="dt-muted" style={{ marginTop: 6, fontSize: 10 }}>
          Powered by yt-dlp. All music is streamed/downloaded on demand from YouTube into shared
          memory (/dev/shm RAMDisk) to avoid SSD write operations.
        </div>
      </div>
    </div>
  );
};
