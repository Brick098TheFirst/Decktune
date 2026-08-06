import { useSyncExternalStore } from "react";
import type { Track, PlayerState } from "./types";

/**
 * Global PlayerEngine singleton. Uses a single HTMLAudioElement so that music
 * keeps playing even when the Steam Quick Access Menu (which hosts Decky
 * plugins) closes. React components observe state via useSyncExternalStore.
 *
 * The engine does NOT know how to download audio (that's backend work done by
 * the React host). When the engine needs a new track it calls the registered
 * `prepareHandler(track, index)`. The host then prepares (downloads) the audio
 * and calls `engine.playPrepared(track, url)`.
 */

type Listener = () => void;
type PrepareHandler = (track: Track, index: number) => void;

class PlayerEngine {
  private audio: HTMLAudioElement;
  private listeners = new Set<Listener>();
  prepareHandler: PrepareHandler | null = null;
  private state: PlayerState = {
    track: null,
    playing: false,
    position: 0,
    duration: 0,
    queue: [],
    queueIndex: -1,
    shuffle: false,
    repeat: "off",
    volume: 0.9,
    loading: false,
  };

  constructor() {
    this.audio = new Audio();
    this.audio.preload = "auto";
    this.audio.volume = this.state.volume;

    this.audio.addEventListener("timeupdate", () => {
      this.state.position = this.audio.currentTime;
      this.state.duration = this.audio.duration || this.state.track?.duration || 0;
      this.emit();
    });
    this.audio.addEventListener("ended", () => this.onEnded());
    this.audio.addEventListener("playing", () => {
      this.state.playing = true;
      this.state.loading = false;
      this.emit();
    });
    this.audio.addEventListener("pause", () => {
      this.state.playing = false;
      this.state.loading = false;
      this.emit();
    });
    this.audio.addEventListener("waiting", () => {
      this.state.loading = true;
      this.emit();
    });
    this.audio.addEventListener("error", () => {
      this.state.loading = false;
      this.emit();
    });
  }

  private emit() {
    this.listeners.forEach((l) => l());
  }

  subscribe = (fn: Listener) => {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  };

  getState = () => this.state;

  private requestTrack() {
    const s = this.state;
    const track = s.queue[s.queueIndex];
    if (!track) return;
    s.loading = true;
    this.emit();
    if (this.prepareHandler) this.prepareHandler(track, s.queueIndex);
  }

  /** Begin playing a queue from a given index (auto-starts first track). */
  playQueue(queue: Track[], index = 0) {
    if (queue.length === 0) return;
    this.state.queue = queue;
    this.state.queueIndex = Math.max(0, index);
    this.requestTrack();
  }

  /** Called by the host after the track is downloaded and a playable URL known.
   *  If `url` is empty the track failed to prepare — we stop the spinner without
   *  trying to play a broken source. */
  playPrepared(track: Track, url: string) {
    this.state.track = track;
    this.state.loading = false;
    if (url) {
      this.audio.src = url;
      this.audio.play().catch(() => {});
    }
    this.emit();
  }

  setVolume(v: number) {
    this.state.volume = Math.max(0, Math.min(1, v));
    this.audio.volume = this.state.volume;
    this.emit();
  }

  setShuffle(on: boolean) {
    this.state.shuffle = on;
    this.emit();
  }

  cycleRepeat() {
    const order: PlayerState["repeat"][] = ["off", "all", "one"];
    const i = order.indexOf(this.state.repeat);
    this.state.repeat = order[(i + 1) % order.length];
    this.emit();
  }

  toggle() {
    if (this.audio.paused) {
      this.audio.play().catch(() => {});
      this.state.loading = true;
    } else {
      this.audio.pause();
    }
    this.emit();
  }

  seek(seconds: number) {
    if (this.audio.duration) this.audio.currentTime = seconds;
  }

  private onEnded() {
    const s = this.state;
    if (s.repeat === "one" && s.track) {
      this.audio.currentTime = 0;
      this.audio.play().catch(() => {});
      return;
    }
    this.next();
  }

  next() {
    const s = this.state;
    if (s.queue.length === 0) return;
    if (s.shuffle) {
      let idx = Math.floor(Math.random() * s.queue.length);
      if (s.queue.length > 1 && idx === s.queueIndex) idx = (idx + 1) % s.queue.length;
      this.state.queueIndex = idx;
      this.requestTrack();
      return;
    }
    let idx = s.queueIndex + 1;
    if (idx >= s.queue.length) {
      if (s.repeat === "all") idx = 0;
      else return;
    }
    this.state.queueIndex = idx;
    this.requestTrack();
  }

  prev() {
    const s = this.state;
    if (s.queue.length === 0) return;
    if (this.audio.currentTime > 3) {
      this.audio.currentTime = 0;
      return;
    }
    let idx = s.queueIndex - 1;
    if (idx < 0) {
      if (s.repeat === "all") idx = s.queue.length - 1;
      else return;
    }
    this.state.queueIndex = idx;
    this.requestTrack();
  }

  jumpTo(index: number) {
    const s = this.state;
    if (index < 0 || index >= s.queue.length) return;
    this.state.queueIndex = index;
    this.requestTrack();
  }
}

export const player = new PlayerEngine();

/** React hook to read player state. */
export function usePlayerState(): PlayerState {
  return useSyncExternalStore(player.subscribe, player.getState);
}
