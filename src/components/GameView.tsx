import { FC, useEffect, useState } from "react";
import { DTextField } from "./fields";
import { DeckTuneAPI } from "../lib/api";
import { useGameDetection } from "../lib/useGame";
import { player, usePlayerState } from "../lib/player";
import { TrackRow, FocusButton } from "./common";
import type { Track } from "../lib/types";

export const GameView: FC<{ api: DeckTuneAPI }> = ({ api }) => {
  const { game } = useGameDetection(api);
  const ps = usePlayerState();

  const [query, setQuery] = useState("");
  const [viewName, setViewName] = useState("");
  const [tracks, setTracks] = useState<Track[]>([]);
  const [loading, setLoading] = useState(false);
  const [notFound, setNotFound] = useState(false);

  const loadGame = async (name: string) => {
    if (!name.trim()) return;
    setViewName(name);
    setLoading(true);
    setNotFound(false);
    try {
      const r = await api.getOstForGame(name, 40);
      setTracks(r);
      if (r.length === 0) setNotFound(true);
    } catch {
      setTracks([]);
      setNotFound(true);
    } finally {
      setLoading(false);
    }
  };

  // load current game OST automatically
  useEffect(() => {
    if (game.name) loadGame(game.name);
  }, [game.name]);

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
        <div className="dt-empty">Loading soundtrack…</div>
      ) : viewName ? (
        <div className="dt-section">
          <h2 style={{ fontSize: 16, fontWeight: 700, margin: "0 0 10px 2px" }}>
            🎶 {viewName} — Soundtrack
          </h2>
          {tracks.length ? (
            <>
              <FocusButton className="dt-block" onClick={() => player.playQueue(tracks, 0)}>
                ▶ Play soundtrack in order
              </FocusButton>
              <div style={{ height: 8 }} />
              {tracks.map((t, i) => (
                <TrackRow
                  key={t.id}
                  track={t}
                  index={i + 1}
                  active={ps.track?.id === t.id}
                  onClick={() => player.playQueue(tracks, i)}
                />
              ))}
            </>
          ) : notFound ? (
            <div className="dt-empty">
              Couldn't find a soundtrack for "{viewName}".
              <br />
              <span className="dt-muted">
                It may be under a different name. Try the Search tab to find its songs manually.
              </span>
            </div>
          ) : (
            <div className="dt-empty">No songs found.</div>
          )}
        </div>
      ) : (
        <div className="dt-empty">
          Launch a game or search one above to pull up its soundtrack in order.
          <br />
          <span className="dt-muted">Non-Steam games (e.g. undertaleyellow.exe) are detected automatically.</span>
        </div>
      )}
    </div>
  );
};
