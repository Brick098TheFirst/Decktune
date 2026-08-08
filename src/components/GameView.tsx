import { FC, useEffect, useRef, useState } from "react";
import { DTextField } from "./fields";
import { DeckTuneAPI } from "../lib/api";
import { useGameDetection } from "../lib/useGame";
import { player, usePlayerState } from "../lib/player";
import { TrackRow, FocusButton } from "./common";
import type { SoundtrackResult, Track } from "../lib/types";

function sourceLabel(details: SoundtrackResult): string {
  switch (details.source) {
    case "youtube_music_album":
      return "YouTube Music album";
    case "bandcamp_album":
      return "Bandcamp album";
    case "soundcloud_set":
      return "SoundCloud album";
    case "youtube_playlist":
      return "YouTube playlist";
    case "youtube_track_matching":
      return "individually matched tracks";
    case "youtube_search_fallback":
      return "numbered search fallback";
    default:
      return details.source || "unknown source";
  }
}

function orderLabel(details: SoundtrackResult): string {
  switch (details.ordering) {
    case "album":
      return "official album order";
    case "musicbrainz":
      return "MusicBrainz release order";
    case "playlist":
      return "source playlist order";
    case "track_number_estimate":
      return "estimated title-number order";
    default:
      return details.ordering;
  }
}

export const GameView: FC<{ api: DeckTuneAPI }> = ({ api }) => {
  const { game } = useGameDetection(api);
  const ps = usePlayerState();

  const [query, setQuery] = useState("");
  const [viewName, setViewName] = useState("");
  const [tracks, setTracks] = useState<Track[]>([]);
  const [details, setDetails] = useState<SoundtrackResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [mode, setMode] = useState<"ost" | "related" | "none">("none");
  const requestSerial = useRef(0);

  const loadGame = async (name: string, forceRefresh = false) => {
    const cleanName = name.trim();
    if (!cleanName) return;
    const request = ++requestSerial.current;
    setViewName(cleanName);
    setLoading(true);
    setMode("none");
    setDetails(null);
    try {
      // Resolve an album/playlist container and request every entry. Search
      // result order is never treated as album order by the backend.
      const result = await api.getOstDetails(cleanName, forceRefresh);
      if (request !== requestSerial.current) return;
      if (result && Array.isArray(result.tracks) && result.tracks.length > 0) {
        setTracks(result.tracks);
        setDetails(result);
        setMode("ost");
      } else {
        // Explicitly labelled fallback for games with no discoverable OST.
        const related = await api.getSongsForGame(cleanName, 30);
        if (request !== requestSerial.current) return;
        const safeRelated = Array.isArray(related) ? related : [];
        setTracks(safeRelated);
        setMode(safeRelated.length ? "related" : "none");
      }
    } catch {
      if (request === requestSerial.current) {
        setTracks([]);
        setDetails(null);
        setMode("none");
      }
    } finally {
      if (request === requestSerial.current) setLoading(false);
    }
  };

  // Load the current game OST automatically. The hook only changes the name
  // after a stable Steam/foreground reading, preventing launcher-name flashes.
  useEffect(() => {
    if (game.name) loadGame(game.name);
  }, [game.name]);

  const hasMultipleDiscs = tracks.some((track) => (track.disc_number || 1) > 1);

  return (
    <div>
      <div style={{ display: "flex", gap: 8, marginBottom: 10 }}>
        <DTextField
          className="dt-input"
          placeholder="Search a game (e.g. Undertale, Celeste…)"
          value={query}
          onChange={setQuery}
          onEnter={() => loadGame(query)}
        />
        <FocusButton className="secondary" onClick={() => loadGame(query)}>
          Go
        </FocusButton>
      </div>

      {game.name && game.name !== viewName && (
        <button className="dt-chip active" style={{ marginBottom: 12 }} onClick={() => loadGame(game.name)}>
          🎮 Currently playing: {game.name}
        </button>
      )}

      {loading ? (
        <div className="dt-empty">
          Finding the complete album and validating track order…
          <br />
          <span className="dt-muted">Large soundtracks can take a little longer on first load.</span>
        </div>
      ) : viewName ? (
        <div className="dt-section">
          <h2 style={{ fontSize: 16, fontWeight: 700, margin: "0 0 8px 2px" }}>
            🎶 {details?.album || viewName} — {mode === "ost" ? "Soundtrack" : mode === "related" ? "Related songs" : "No songs found"}
          </h2>

          {details && (
            <div style={{ margin: "0 2px 10px", lineHeight: 1.45 }}>
              <div>
                <span className={`dt-chip ${details.complete ? "active" : ""}`}>
                  {details.complete ? "✓ Complete" : "⚠ Partial"} · {details.available_tracks}
                  {details.expected_tracks > 0 ? `/${details.expected_tracks}` : ""} tracks
                </span>
              </div>
              <div className="dt-muted" style={{ marginTop: 5 }}>
                {sourceLabel(details)} · {orderLabel(details)}
                {details.cached ? " · cached" : ""}
              </div>
              {!details.complete && details.message && (
                <div className="dt-muted" style={{ marginTop: 4 }}>{details.message}</div>
              )}
              {details.missing_tracks.length > 0 && (
                <div className="dt-muted" style={{ marginTop: 4 }}>
                  Missing: {details.missing_tracks.slice(0, 4).join(", ")}
                  {details.missing_tracks.length > 4 ? ` +${details.missing_tracks.length - 4} more` : ""}
                </div>
              )}
            </div>
          )}

          {tracks.length ? (
            <>
              <div style={{ display: "flex", gap: 8 }}>
                <FocusButton className="dt-block" onClick={() => player.playQueue(tracks, 0)}>
                  ▶ Play all in order ({tracks.length})
                </FocusButton>
                {mode === "ost" && (
                  <FocusButton className="secondary" onClick={() => loadGame(viewName, true)}>
                    ↻ Refresh
                  </FocusButton>
                )}
              </div>
              <div style={{ height: 8 }} />
              {tracks.map((track, index) => {
                const position = hasMultipleDiscs
                  ? `${track.disc_number || 1}.${track.track_number || index + 1}`
                  : track.track_number || index + 1;
                return (
                  <TrackRow
                    key={`${track.id}-${index}`}
                    track={track}
                    index={position}
                    active={ps.track?.id === track.id && ps.queueIndex === index}
                    onClick={() => player.playQueue(tracks, index)}
                  />
                );
              })}
            </>
          ) : (
            <div className="dt-empty">
              Couldn't find a soundtrack or songs for "{viewName}".
              <br />
              <span className="dt-muted">It may be under a different release title. Try a more exact game name.</span>
            </div>
          )}
        </div>
      ) : (
        <div className="dt-empty">
          Launch a game or search one above to pull up its complete soundtrack in album order.
          <br />
          <span className="dt-muted">Steam, non-Steam, Proton, native, and emulator launches are checked automatically.</span>
        </div>
      )}
    </div>
  );
};
