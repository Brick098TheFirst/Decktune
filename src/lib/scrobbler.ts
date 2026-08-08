import type { DeckTuneAPI } from "./api";
import { player } from "./player";
import type { Track } from "./types";

/**
 * Turns the player state into Last.fm events. Listening time is accumulated
 * only while audio is actually playing. A track is sent once at Last.fm's
 * standard threshold: half its duration, capped at four minutes (never for
 * tracks of 30 seconds or less). The backend keeps credentials private.
 */
export class Scrobbler {
  private track: Track | null = null;
  private startedAt = 0;
  private listened = 0;
  private activeSince: number | null = null;
  private sentNowPlaying = false;
  private scrobbled = false;
  private unsubscribe: (() => void) | null = null;

  constructor(private api: DeckTuneAPI) {}
  start() { this.unsubscribe = player.subscribe(() => this.onState()); this.onState(); }
  stop() { this.flushTime(); this.unsubscribe?.(); this.unsubscribe = null; }

  private flushTime() {
    if (this.activeSince !== null) {
      this.listened += Math.max(0, (Date.now() - this.activeSince) / 1000);
      this.activeSince = null;
    }
  }
  private reset(track: Track | null) {
    this.flushTime(); this.track = track; this.startedAt = Math.floor(Date.now() / 1000);
    this.listened = 0; this.sentNowPlaying = false; this.scrobbled = false;
  }
  private onState() {
    const state = player.getState();
    if (state.track !== this.track) this.reset(state.track);
    if (!this.track) return;
    if (state.playing) {
      if (this.activeSince === null) this.activeSince = Date.now();
      if (!this.sentNowPlaying) {
        this.sentNowPlaying = true;
        this.api.lastfmNowPlaying(this.track).catch(() => {});
      }
      // State changes are frequent (timeupdate); use current wall time so a
      // long uninterrupted listen can qualify without waiting for a pause.
      const liveListened = this.listened + (Date.now() - this.activeSince) / 1000;
      const duration = state.duration || this.track.duration || 0;
      const threshold = duration > 30 ? Math.min(duration / 2, 240) : Infinity;
      if (!this.scrobbled && liveListened >= threshold) {
        this.scrobbled = true;
        this.api.lastfmScrobble(this.track, this.startedAt).catch(() => {});
      }
    } else this.flushTime();
  }
}
