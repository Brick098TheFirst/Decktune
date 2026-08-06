import type { Track } from "./types";

const KEY = "decktune.recent";

export function getRecent(): Track[] {
  try {
    return JSON.parse(localStorage.getItem(KEY) || "[]");
  } catch {
    return [];
  }
}

export function addRecent(track: Track): Track[] {
  const list = getRecent().filter((t) => t.id !== track.id);
  list.unshift(track);
  const trimmed = list.slice(0, 20);
  try {
    localStorage.setItem(KEY, JSON.stringify(trimmed));
  } catch {
    /* ignore quota */
  }
  return trimmed;
}
