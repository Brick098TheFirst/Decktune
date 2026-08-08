import { FC } from "react";
import { Focusable } from "@decky/ui";
import type { Track } from "../lib/types";

export function formatDuration(sec: number): string {
  if (!sec || sec <= 0) return "--:--";
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${m}:${s.toString().padStart(2, "0")}`;
}

export function formatBytes(b: number): string {
  if (!b) return "0 B";
  const u = ["B", "KB", "MB", "GB"];
  let i = 0;
  while (b >= 1024 && i < u.length - 1) {
    b /= 1024;
    i++;
  }
  return `${b.toFixed(1)} ${u[i]}`;
}

/** A controller-friendly button: wrapped in Focusable (gamepad "A" activates). */
export const FocusButton: FC<{
  className?: string;
  onClick: () => void;
  disabled?: boolean;
  children: React.ReactNode;
}> = ({ className, onClick, disabled, children }) => {
  const cls = `dt-btn ${className || ""}`.trim();
  const action = () => {
    if (!disabled) onClick();
  };
  return (
    <Focusable className={cls} onActivate={action} onClick={action} focusClassName="dt-focused">
      {children}
    </Focusable>
  );
};

/** Small, consistent thumbnail. Rewrites any YouTube thumbnail URL to the
 *  small `mqdefault` (320x180) size so it never blows up to full screen. */
function isYouTubeTrack(t: Track): boolean {
  return (
    t.source === "youtube" ||
    t.source?.startsWith("youtube_") === true ||
    /(?:youtube\.com|youtu\.be)/i.test(t.webpage_url || t.url || "")
  );
}

export function art(t: Track): string {
  if (t.id && isYouTubeTrack(t)) {
    return `https://i.ytimg.com/vi/${t.id}/mqdefault.jpg`;
  }
  return t.thumbnail || "";
}

/** Larger thumbnail for the Now Playing hero (still bounded, not full screen). */
export function artLarge(t: Track): string {
  if (t.id && isYouTubeTrack(t)) {
    return `https://i.ytimg.com/vi/${t.id}/hqdefault.jpg`;
  }
  return t.thumbnail || "";
}

export const SectionTitle: FC<{ icon?: string; children: React.ReactNode }> = ({
  icon,
  children,
}) => (
  <div className="dt-section">
    <h2>
      {icon && <span>{icon}</span>}
      {children}
    </h2>
  </div>
);

/** A clickable album-art card (used in grids). Controller-friendly. */
export const TrackCard: FC<{
  track: Track;
  onPlay: () => void;
  sub?: string;
}> = ({ track, onPlay, sub }) => (
  <Focusable
    className="dt-card"
    onActivate={onPlay}
    onClick={onPlay}
    focusClassName="dt-focused"
  >
    <div className="dt-art">
      <img src={art(track)} alt="" loading="lazy" />
      <div className="dt-playoverlay">
        <span style={{ fontSize: 22 }}>▶</span>
      </div>
      {track.duration > 0 && (
        <span className="dt-badge">{formatDuration(track.duration)}</span>
      )}
    </div>
    <div className="dt-tracktitle">{track.title}</div>
    <div className="dt-trackartist">{sub || track.uploader}</div>
  </Focusable>
);

/** A compact horizontal row. Controller-friendly. */
export const TrackRow: FC<{
  track: Track;
  active?: boolean;
  index?: number | string;
  onClick: () => void;
  right?: React.ReactNode;
}> = ({ track, active, index, onClick, right }) => (
  <Focusable
    className={`dt-row ${active ? "active" : ""}`}
    onActivate={onClick}
    onClick={onClick}
    focusClassName="dt-focused"
  >
    {index !== undefined && (
      <span className="dt-muted" style={{ width: 30, textAlign: "center", flexShrink: 0 }}>
        {index}
      </span>
    )}
    <img className="dt-rowart" src={art(track)} alt="" loading="lazy" />
    <div className="dt-rowbody">
      <div className="dt-tracktitle">{track.title}</div>
      <div className="dt-trackartist">{track.uploader}</div>
    </div>
    <span className="dt-muted">{formatDuration(track.duration)}</span>
    {right}
  </Focusable>
);
