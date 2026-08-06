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
}

export interface DepsInfo {
  ytdlp: boolean;
  ytdlp_version?: string;
  ytdlp_source?: string;
  ffmpeg: boolean;
  root: boolean;
  music_dir: string;
  stream_port: number;
}

export interface CacheInfo {
  count: number;
  bytes: number;
  dir: string;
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
