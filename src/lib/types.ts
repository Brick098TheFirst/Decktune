export interface Track {
  id: string;
  title: string;
  uploader: string;
  channel_id?: string;
  duration: number;
  thumbnail: string;
  webpage_url: string;
  url: string;
  /** 'song' (audio/music) or 'video' (music video, gameplay, etc.) */
  type?: "song" | "video";
  /** Authoritative album position when this came from an OST container. */
  track_number?: number;
  disc_number?: number;
  album?: string;
  canonical_title?: string;
  youtube_title?: string;
  playlist_id?: string;
  cache_key?: string;
  source?: string;
}

export interface SoundtrackResult {
  game: string;
  tracks: Track[];
  album: string;
  artist: string;
  source:
    | "youtube_music_album"
    | "youtube_playlist"
    | "bandcamp_album"
    | "soundcloud_set"
    | "youtube_track_matching"
    | "youtube_search_fallback"
    | "none"
    | string;
  source_url: string;
  ordering: "album" | "playlist" | "musicbrainz" | "track_number_estimate" | "none" | string;
  complete: boolean;
  verified_by: "musicbrainz" | "source_playlist" | "musicbrainz_partial" | "source_playlist_partial" | "none" | string;
  expected_tracks: number;
  available_tracks: number;
  returned_tracks: number;
  missing_tracks: string[];
  unavailable_tracks: string[];
  message: string;
  cached: boolean;
  truncated: boolean;
  resolved_at?: number;
  resolution_seconds?: number;
}

export interface PlaybackInfo {
  url: string;
  path: string;
  cached: boolean;
}

export interface DownloadState {
  active: boolean;
  title: string;
  progress: number;
  speed: number;
  eta: number;
}

export interface Playlist {
  id: string;
  name: string;
  tracks: Track[];
  createdAt: number;
  art?: string;
}

export interface PlaylistsData {
  playlists: Record<string, Playlist>;
  favorites: Track[];
}

export interface GameInfo {
  name: string;
  process: string;
  source: "steam" | "process" | "both" | "none";
  appid?: number;
  pid?: number;
  confidence?: number;
  detector_source?: string;
}

export interface DepsInfo {
  ytdlp: boolean;
  ytdlp_version?: string;
  ytdlp_source?: string;
  js_runtime?: boolean;
  js_runtime_source?: string;
  ffmpeg: boolean;
  root: boolean;
  music_dir: string;
  is_shm?: boolean;
  shm_available?: boolean;
  stream_port: number;
}

export interface CacheInfo {
  count: number;
  bytes: number;
  dir: string;
  is_shm?: boolean;
  shm_available?: boolean;
  storage_type?: "shm" | "tmp";
  storage_label?: string;
  preference?: "shm" | "tmp" | string;
  error?: string;
}

export interface PlayerState {
  track: Track | null;
  playing: boolean;
  position: number;
  duration: number;
  queue: Track[];
  queueIndex: number;
  shuffle: boolean;
  repeat: "off" | "all" | "one";
  volume: number;
  loading: boolean;
}
