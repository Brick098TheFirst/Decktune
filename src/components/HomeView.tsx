import { FC, useEffect, useState } from "react";
import { Focusable } from "@decky/ui";
import { DeckTuneAPI } from "../lib/api";
import { player, usePlayerState } from "../lib/player";
import { useGameDetection } from "../lib/useGame";
import { getRecent, addRecent } from "../lib/recent";
import { TrackCard, SectionTitle, formatDuration } from "./common";
import type { Track } from "../lib/types";

export const HomeView: FC<{ api: DeckTuneAPI }> = ({ api }) => {
  const { game } = useGameDetection(api);

  const s = usePlayerState();
  const [ost, setOst] = useState<Track[]>([]);
  const [recs, setRecs] = useState<Track[]>([]);
  const [recent, setRecent] = useState<Track[]>(getRecent());
  const [loadingOst, setLoadingOst] = useState(false);
  const [loadingRecs, setLoadingRecs] = useState(false);

  useEffect(() => {
    if (s.track) {
      setRecent(addRecent(s.track));
    }
  }, [s.track?.id]);

  useEffect(() => {
    let active = true;
    if (game.name) {
      setLoadingOst(true);
      api.getOstForGame(game.name)
        .then((result) => {
          if (active) setOst(Array.isArray(result) ? result.slice(0, 8) : []);
        })
        .catch(() => {
          if (active) setOst([]);
        })
        .finally(() => {
          if (active) setLoadingOst(false);
        });
    } else {
      setOst([]);
      setLoadingOst(false);
    }
    return () => {
      active = false;
    };
  }, [game.name]);

  useEffect(() => {
    setLoadingRecs(true);
    api.search("popular video game music 2026", 8)
      .then(setRecs)
      .finally(() => setLoadingRecs(false));
  }, []);

  const playAll = (tracks: Track[], idx = 0) => {
    player.playQueue(tracks, idx);
  };

  return (
    <div>
      {game.name ? (
        <div className="dt-banner">
          <span className="dt-bannericon">🎮</span>
          <div style={{ flex: 1 }}>
            <div className="dt-muted">
              Music for your current game
              {game.source === "process" ? " (detected from running process)" : ""}
            </div>
            <div style={{ fontSize: 20, fontWeight: 700 }}>{game.name}</div>
            <div className="dt-muted">Non-Steam & raw .exe games are detected automatically.</div>
          </div>
        </div>
      ) : (
        <div className="dt-banner" style={{ background: "rgba(23,26,33,0.9)" }}>
          <span className="dt-bannericon">🎵</span>
          <div>
            <div style={{ fontSize: 18, fontWeight: 700 }}>Welcome to DeckTune</div>
            <div className="dt-muted">
              Launch a game and I'll pull up its OST. Or search for anything below.
            </div>
          </div>
        </div>
      )}

      {game.name && (
        <div className="dt-section">
          <SectionTitle icon="🎶">Soundtrack for {game.name}</SectionTitle>
          {loadingOst ? (
            <div className="dt-empty">Finding tracks…</div>
          ) : ost.length ? (
            <div className="dt-grid">
              {ost.map((t, index) => (
                <TrackCard
                  key={`${t.id}-${index}`}
                  track={t}
                  sub={t.uploader}
                  onPlay={() => playAll(ost, ost.indexOf(t))}
                />
              ))}
            </div>
          ) : (
            <div className="dt-empty">
              Couldn't find a soundtrack for "{game.name}".
              <br />
              <span className="dt-muted">Try the Search or Games tab to find its songs.</span>
            </div>
          )}
        </div>
      )}

      {recent.length > 0 && (
        <div className="dt-section">
          <SectionTitle icon="🕘">Recently played</SectionTitle>
          <div className="dt-grid">
            {recent.slice(0, 6).map((t) => (
              <TrackCard key={t.id} track={t} onPlay={() => playAll([t])} />
            ))}
          </div>
        </div>
      )}

      <div className="dt-section">
        <SectionTitle icon="✨">Popular game music</SectionTitle>
        {loadingRecs ? (
          <div className="dt-empty">Loading…</div>
        ) : (
          <div className="dt-grid">
            {recs.map((t) => (
              <TrackCard key={t.id} track={t} onPlay={() => playAll(recs, recs.indexOf(t))} />
            ))}
          </div>
        )}
      </div>

      {s.track && (
        <Focusable style={{ marginBottom: 20 }}>
          <div className="dt-pill">
            <span>Now playing: {s.track.title}</span>
            <span>·</span>
            <span>{formatDuration(s.duration || s.track.duration)}</span>
          </div>
        </Focusable>
      )}
    </div>
  );
};
