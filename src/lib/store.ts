import { useSyncExternalStore } from "react";
import { DeckTuneAPI } from "./api";
import type { Playlist, Track } from "./types";

/**
 * Lightweight module-level store for playlists + favorites. Persists to the
 * backend (JSON settings) and re-renders subscribed React components.
 */

type Listener = () => void;

function uid(): string {
  return Math.random().toString(36).slice(2, 10) + Date.now().toString(36);
}

class LibraryStore {
  private listeners = new Set<Listener>();
  private playlists: Record<string, Playlist> = {};
  private favorites: Track[] = [];
  private api: DeckTuneAPI | null = null;
  private snapshot: { playlists: Record<string, Playlist>; favorites: Track[] } = {
    playlists: this.playlists,
    favorites: this.favorites,
  };

  attach(api: DeckTuneAPI) {
    this.api = api;
  }

  async load() {
    if (!this.api) return;
    try {
      const data = await this.api.getPlaylists();
      this.playlists = data.playlists || {};
      this.favorites = data.favorites || [];
      this.rebuildSnapshot();
      this.emit();
    } catch (e) {
      console.error("load library failed", e);
    }
  }

  // IMPORTANT: keep the SAME snapshot object reference between changes, and only
  // rebuild it inside a mutation. useSyncExternalStore compares snapshots with
  // Object.is; returning a fresh object every call would cause an infinite
  // re-render loop and crash the plugin.
  private rebuildSnapshot() {
    this.snapshot = { playlists: this.playlists, favorites: this.favorites };
  }

  private emit() {
    this.listeners.forEach((l) => l());
  }

  subscribe = (fn: Listener) => {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  };

  get = () => this.snapshot;

  private async persist() {
    try {
      await this.api?.savePlaylists(this.playlists, this.favorites);
    } catch (e) {
      console.error("persist failed", e);
    }
  }

  isFavorite(id: string) {
    return this.favorites.some((t) => t.id === id);
  }

  toggleFavorite(track: Track) {
    if (this.isFavorite(track.id)) {
      this.favorites = this.favorites.filter((t) => t.id !== track.id);
    } else {
      this.favorites.unshift(track);
    }
    this.rebuildSnapshot();
    this.emit();
    this.persist();
  }

  createPlaylist(name: string): string {
    const id = uid();
    this.playlists[id] = {
      id,
      name: name || "New Playlist",
      tracks: [],
      createdAt: Date.now(),
    };
    this.rebuildSnapshot();
    this.emit();
    this.persist();
    return id;
  }

  renamePlaylist(id: string, name: string) {
    if (this.playlists[id]) {
      this.playlists[id].name = name;
      this.rebuildSnapshot();
      this.emit();
      this.persist();
    }
  }

  addToPlaylist(playlistId: string, track: Track) {
    const pl = this.playlists[playlistId];
    if (!pl || pl.tracks.some((t) => t.id === track.id)) return;
    pl.tracks.push(track);
    if (!pl.art) pl.art = track.thumbnail;
    this.rebuildSnapshot();
    this.emit();
    this.persist();
  }

  removeFromPlaylist(playlistId: string, trackId: string) {
    const pl = this.playlists[playlistId];
    if (pl) {
      pl.tracks = pl.tracks.filter((t) => t.id !== trackId);
      pl.art = pl.tracks[0]?.thumbnail || "";
      this.rebuildSnapshot();
      this.emit();
      this.persist();
    }
  }

  removePlaylist(playlistId: string) {
    delete this.playlists[playlistId];
    this.rebuildSnapshot();
    this.emit();
    this.persist();
  }
}

export const library = new LibraryStore();

export function useLibrary() {
  return useSyncExternalStore(library.subscribe, library.get);
}
