import { FC } from "react";
import { Focusable } from "@decky/ui";
import { player, usePlayerState } from "../lib/player";
import { library } from "../lib/store";
import { artLarge, formatDuration } from "./common";

/** A dedicated "Now Playing" section: big art, metadata, and full controls. */
export const NowPlayingView: FC = () => {
  const s = usePlayerState();
  const pct = s.duration > 0 ? (s.position / s.duration) * 100 : 0;
  const isFav = s.track ? library.isFavorite(s.track.id) : false;

  if (!s.track) {
    return (
      <div className="dt-empty">
        Nothing playing yet.
        <br />
        Search for a song and tap play to get started.
      </div>
    );
  }

  const seek = (e: React.MouseEvent) => {
    const rect = (e.currentTarget as HTMLElement).getBoundingClientRect();
    const frac = (e.clientX - rect.left) / rect.width;
    player.seek(frac * s.duration);
  };

  return (
    <div className="dt-np">
      {/* hero art */}
      <div className="dt-np-art">
        <img src={artLarge(s.track)} alt="" />
      </div>

      <div className="dt-np-title">{s.track.title}</div>
      <div className="dt-np-artist">{s.track.uploader}</div>
      {s.track.type === "video" && <span className="dt-pill">video</span>}

      {/* progress */}
      <div className="dt-progress" style={{ margin: "12px 0 4px" }} onClick={seek}>
        <div style={{ width: `${pct}%` }} />
      </div>
      <div className="dt-pb-times">
        <span>{formatDuration(s.position)}</span>
        <span>{formatDuration(s.duration || s.track.duration || 0)}</span>
      </div>

      {/* transport */}
      <div className="dt-np-controls">
        <Focusable className="dt-np-btn" onActivate={() => player.prev()} onClick={() => player.prev()} focusClassName="dt-focused">⏮</Focusable>
        <Focusable
          className="dt-np-btn big primary"
          onActivate={() => player.toggle()}
          onClick={() => player.toggle()}
          focusClassName="dt-focused"
        >
          {s.loading ? <span className="dt-spin" /> : s.playing ? "⏸" : "▶"}
        </Focusable>
        <Focusable className="dt-np-btn" onActivate={() => player.next()} onClick={() => player.next()} focusClassName="dt-focused">⏭</Focusable>
        <Focusable
          className={`dt-np-btn ${s.shuffle ? "" : "dim"}`}
          onActivate={() => player.setShuffle(!s.shuffle)}
          onClick={() => player.setShuffle(!s.shuffle)}
          focusClassName="dt-focused"
        >🔀</Focusable>
        <Focusable
          className="dt-np-btn"
          onActivate={() => player.cycleRepeat()}
          onClick={() => player.cycleRepeat()}
          focusClassName="dt-focused"
        >
          {s.repeat === "one" ? "🔂" : s.repeat === "all" ? "🔁" : "↻"}
        </Focusable>
        <Focusable
          className={`dt-np-btn ${isFav ? "" : "dim"}`}
          onActivate={() => s.track && library.toggleFavorite(s.track)}
          onClick={() => s.track && library.toggleFavorite(s.track)}
          focusClassName="dt-focused"
        >{isFav ? "❤️" : "🤍"}</Focusable>
      </div>

      {/* volume */}
      <div className="dt-np-volume">
        <span className="dt-muted">Vol</span>
        <input
          type="range"
          min={0}
          max={1}
          step={0.01}
          value={s.volume}
          onChange={(e) => player.setVolume(parseFloat(e.target.value))}
        />
      </div>

      {/* queue */}
      {s.queue.length > 0 && (
        <div className="dt-section" style={{ marginTop: 16 }}>
          <h2>Up next</h2>
          {s.queue.slice(s.queueIndex + 1, s.queueIndex + 8).map((t) => (
            <div key={t.id} className="dt-np-queue-row">
              <span className="dt-muted">{formatDuration(t.duration)}</span>
              <span style={{ flex: 1, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
                {t.title}
              </span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
