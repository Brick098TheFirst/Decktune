import { callable } from "@decky/api";
import type {
  Track,
  PlaybackInfo,
  DownloadState,
  PlaylistsData,
  GameInfo,
  DepsInfo,
  CacheInfo,
  SoundtrackResult,
} from "./types";

/**
 * Typed wrappers over decky's `callable` (which binds each route 1:1 to a
 * method on the Plugin class in main.py).
 */
export const search = callable<[query: string, limit?: number], Track[]>("search");
export const searchSongs = callable<[query: string, limit?: number], Track[]>("search_songs");
export const searchVideos = callable<[query: string, limit?: number], Track[]>("search_videos");
export const getRecommendations = callable<[trackId: string, limit?: number], Track[]>(
  "get_recommendations"
);
export const getOstForGame = callable<[game: string, limit?: number], Track[]>("get_ost_for_game");
export const getOstDetails = callable<[game: string, forceRefresh?: boolean], SoundtrackResult>(
  "get_ost_details"
);
export const getSongsForGame = callable<[game: string, limit?: number], Track[]>("get_songs_for_game");
export const prepareTrack = callable<[track: Track], PlaybackInfo>("prepare_track");
export const getDownloadState = callable<[], DownloadState>("get_download_state");
export const getStreamBase = callable<[], string>("get_stream_base");
export const getPlaylists = callable<[], PlaylistsData>("get_playlists");
export const savePlaylists = callable<[playlists: unknown, favorites: Track[]], boolean>(
  "save_playlists"
);
export const detectGame = callable<
  [steamName?: string, appId?: number, processHint?: string],
  GameInfo
>("detect_game");
export const checkDeps = callable<[], DepsInfo>("check_deps");
export const installYtdlp = callable<[], string>("install_ytdlp");
export const getCacheInfo = callable<[], CacheInfo>("get_cache_info");
export const setCacheStorage = callable<[preference: "shm" | "tmp"], CacheInfo>("set_cache_storage");
export const clearCache = callable<[], boolean | { error: string }>("clear_cache");
export const getLogFile = callable<[], { path: string; dir: string }>("get_log_file");
export const fetchLogs = callable<[n?: number], { lines?: string[]; path?: string; error?: string }>(
  "fetch_logs"
);

export interface LastFmStatus { configured: boolean; connected: boolean; username: string; error?: string; }
export const lastfmStatus = callable<[], LastFmStatus>("lastfm_status");
export const lastfmConfigure = callable<[apiKey: string, apiSecret: string], { ok?: boolean; error?: string }>("lastfm_configure");
export const lastfmBeginAuth = callable<[], { url?: string; error?: string }>("lastfm_begin_auth");
export const lastfmFinishAuth = callable<[], { ok?: boolean; username?: string; error?: string }>("lastfm_finish_auth");
export const lastfmDisconnect = callable<[], boolean | { error: string }>("lastfm_disconnect");
export const lastfmNowPlaying = callable<[track: Track], { ok?: boolean; skipped?: string; error?: string }>("lastfm_now_playing");
export const lastfmScrobble = callable<[track: Track, startedAt: number], { ok?: boolean; skipped?: string; error?: string }>("lastfm_scrobble");

/** Small facade so the rest of the app can keep a single `api` object. */
export class DeckTuneAPI {
  search = search;
  searchSongs = searchSongs;
  searchVideos = searchVideos;
  getRecommendations = getRecommendations;
  getOstForGame = getOstForGame;
  getOstDetails = getOstDetails;
  getSongsForGame = getSongsForGame;
  prepareTrack = prepareTrack;
  getDownloadState = getDownloadState;
  getStreamBase = getStreamBase;
  getPlaylists = getPlaylists;
  savePlaylists = savePlaylists;
  detectGame = detectGame;
  checkDeps = checkDeps;
  installYtdlp = installYtdlp;
  getCacheInfo = getCacheInfo;
  setCacheStorage = setCacheStorage;
  clearCache = clearCache;
  getLogFile = getLogFile;
  fetchLogs = fetchLogs;
  lastfmStatus = lastfmStatus;
  lastfmConfigure = lastfmConfigure;
  lastfmBeginAuth = lastfmBeginAuth;
  lastfmFinishAuth = lastfmFinishAuth;
  lastfmDisconnect = lastfmDisconnect;
  lastfmNowPlaying = lastfmNowPlaying;
  lastfmScrobble = lastfmScrobble;
}
