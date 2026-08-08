import { FC, useEffect, useRef, useState } from "react";
import { Focusable } from "@decky/ui";
import { player, usePlayerState } from "../lib/player";
import { DeckTuneAPI } from "../lib/api";
import { library, useLibrary } from "../lib/store";
import { art, formatDuration } from "./common";
import { ArtistModal } from "./ArtistModal";
import type { Track } from "../lib/types";
import { Scrobbler } from "../lib/scrobbler";

/** Popover listing playlists so the user can add the current track to one. */
export const AddToPlaylistMenu: FC<{ track: Track; onClose: () => void }> = ({
  track,
  onClose,
}) => {
  const { playlists } = useLibrary();
  const ids = Object.keys(playlists);
  return (
    <div className="dt-popover">
      <div className="dt-muted" style={{ padding: "3px 6px 6px", fontWeight: 600 }}>
        Add "{track.title}"
      </div>
      {ids.length === 0 && (
        <div className="dt-muted" style={{ padding: "3px 6px" }}>
          No playlists yet — make one in Library.
        </div>
      )}
      {ids.map((id) => (
        <Focusable
          key={id}
          className="dt-row"
          onActivate={() => {
            library.addToPlaylist(id, track);
            onClose();
          }}
          onClick={() => {
            library.addToPlaylist(id, track);
            onClose();
          }}
          focusClassName="dt-focused"
        >
          <div className="dt-tracktitle">{playlists[id].name}</div>
        </Focusable>
      ))}
    </div>
  );
};

/** Wires the global engine to the backend and renders the bottom player bar. */
export const PlayerHost: FC<{ api: DeckTuneAPI }> = ({ api }) => {
  const apiRef = useRef(api);
  apiRef.current = api;

  useEffect(() => {
    const scrobbler = new Scrobbler(apiRef.current);
    scrobbler.start();
    player.prepareHandler = async (track: Track) => {
      try {
        const info = await apiRef.current.prepareTrack(track);
        player.playPrepared(track, info.url);
      } catch (e) {
        console.error("prepare failed", e);
      }
    };
    return () => {
      player.prepareHandler = null;
      scrobbler.stop();
    };
  }, []);

  return <PlayerBar api={api} />;
};

export const PlayerBar: FC<{ api: DeckTuneAPI }> = ({ api }) => {
  const s = usePlayerState();
  const pct = s.duration > 0 ? (s.position / s.duration) * 100 : 0;
  const [menuOpen, setMenuOpen] = useState(false);
  const [artistOpen, setArtistOpen] = useState<string | null>(null);
  const isFav = s.track ? library.isFavorite(s.track.id) : false;

  if (!s.track) {
    return (
      <div className="dt-playerbar">
        <div className="dt-pb-top">
          <div className="dt-pb-art" />
          <div className="dt-pb-meta">
            <div className="dt-tracktitle">Nothing playing</div>
            <div className="dt-trackartist">Search to start a queue</div>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="dt-playerbar-wrap">
      {artistOpen && (
        <ArtistModal api={api} artist={artistOpen} onClose={() => setArtistOpen(null)} />
      )}
      {menuOpen && s.track && (
        <AddToPlaylistMenu track={s.track} onClose={() => setMenuOpen(false)} />
      )}
      <div className="dt-playerbar">
        <div className="dt-pb-top">
          <img className="dt-pb-art" src={art(s.track)} alt="" />
          <div className="dt-pb-meta">
            <div className="dt-tracktitle">{s.track.title}</div>
            <Focusable
              className="dt-trackartist"
              style={{ cursor: "pointer", textDecoration: "underline", display: "inline-block" }}
              onActivate={() => setArtistOpen(s.track!.uploader)}
              onClick={() => setArtistOpen(s.track!.uploader)}
              focusClassName="dt-focused"
            >
              {s.track.uploader} · view artist
            </Focusable>
          </div>
          <div className="dt-pb-btns">
            <Focusable className="dt-pb-btn" onActivate={() => player.prev()} onClick={() => player.prev()} focusClassName="dt-focused">⏮</Focusable>
            <Focusable className="dt-pb-btn primary" onActivate={() => player.toggle()} onClick={() => player.toggle()} focusClassName="dt-focused">
              {s.loading ? <span className="dt-spin" /> : s.playing ? "⏸" : "▶"}
            </Focusable>
            <Focusable className="dt-pb-btn" onActivate={() => player.next()} onClick={() => player.next()} focusClassName="dt-focused">⏭</Focusable>
            <Focusable
              className={`dt-pb-btn ${s.shuffle ? "" : "dim"}`}
              onActivate={() => player.setShuffle(!s.shuffle)}
              onClick={() => player.setShuffle(!s.shuffle)}
              focusClassName="dt-focused"
            >🔀</Focusable>
            <Focusable className="dt-pb-btn" onActivate={() => player.cycleRepeat()} onClick={() => player.cycleRepeat()} focusClassName="dt-focused">
              {s.repeat === "one" ? "🔂" : s.repeat === "all" ? "🔁" : "↻"}
            </Focusable>
            <Focusable
              className={`dt-pb-btn ${isFav ? "" : "dim"}`}
              onActivate={() => s.track && library.toggleFavorite(s.track)}
              onClick={() => s.track && library.toggleFavorite(s.track)}
              focusClassName="dt-focused"
            >{isFav ? "❤️" : "🤍"}</Focusable>
            <Focusable className="dt-pb-btn" onActivate={() => setMenuOpen((v) => !v)} onClick={() => setMenuOpen((v) => !v)} focusClassName="dt-focused">➕</Focusable>
          </div>
        </div>
        <div
          className="dt-progress dt-pb-progress"
          onClick={(e) => {
            const rect = (e.currentTarget as HTMLElement).getBoundingClientRect();
            const frac = (e.clientX - rect.left) / rect.width;
            player.seek(frac * s.duration);
          }}
        >
          <div style={{ width: `${pct}%` }} />
        </div>
        <div className="dt-pb-times">
          <span>{formatDuration(s.position)}</span>
          <span>{formatDuration(s.duration || s.track.duration || 0)}</span>
        </div>
      </div>
    </div>
  );
};
