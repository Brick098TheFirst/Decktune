import { FC, useEffect, useState } from "react";
import { DeckTuneAPI } from "../lib/api";
import { player, usePlayerState } from "../lib/player";
import { TrackRow, FocusButton } from "./common";
import type { Track } from "../lib/types";

/**
 * An in-panel overlay that shows an artist's tracks. Opened from the player
 * bar ("View artist") so you can explore whoever is currently playing without
 * needing a dedicated Artists tab.
 */
export const ArtistModal: FC<{ api: DeckTuneAPI; artist: string; onClose: () => void }> = ({
  api,
  artist,
  onClose,
}) => {
  const [tracks, setTracks] = useState<Track[]>([]);
  const [loading, setLoading] = useState(true);
  const ps = usePlayerState();

  useEffect(() => {
    let alive = true;
    setLoading(true);
    setTracks([]);
    api
      .search(`${artist} songs`, 20)
      .then((r) => {
        if (alive) {
          setTracks(r);
          setLoading(false);
        }
      })
      .catch(() => {
        if (alive) {
          setTracks([]);
          setLoading(false);
        }
      });
    return () => {
      alive = false;
    };
  }, [api, artist]);

  return (
    <div
      style={{
        position: "absolute",
        inset: 0,
        zIndex: 1000,
        background: "rgba(14,17,23,0.99)",
        display: "flex",
        flexDirection: "column",
      }}
    >
      <div style={{ display: "flex", alignItems: "center", gap: 8, padding: "10px 10px 4px" }}>
        <FocusButton onClick={onClose}>← Back</FocusButton>
        <div style={{ fontSize: 16, fontWeight: 700, flex: 1, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
          {artist}
        </div>
        <span className="dt-pill">🎤 Artist</span>
      </div>
      <div style={{ padding: "4px 10px", display: "flex", gap: 8 }}>
        <FocusButton
          className="dt-block"
          onClick={() => tracks.length && player.playQueue(tracks, 0)}
        >
          ▶ Play artist
        </FocusButton>
      </div>
      <div style={{ flex: 1, minHeight: 0, overflowY: "auto", padding: "4px 10px 8px" }}>
        {loading ? (
          <div className="dt-empty">Loading artist…</div>
        ) : tracks.length === 0 ? (
          <div className="dt-empty">No tracks found for this artist.</div>
        ) : (
          tracks.map((t, i) => (
            <TrackRow
              key={t.id}
              track={t}
              index={i + 1}
              active={ps.track?.id === t.id}
              onClick={() => player.playQueue(tracks, i)}
            />
          ))
        )}
      </div>
    </div>
  );
};
