import { useEffect, useRef, useState } from "react";
import { DeckTuneAPI } from "./api";
import type { GameInfo } from "./types";

// Steam's UI exposes `appStore` and `SteamClient` globals at runtime (Decky
// injects into that UI). decky-frontend-lib types `appStore` too narrowly for
// our use, so we reach for it dynamically via `any`.

type AnyApp = { appid?: number | string; display_name?: string; strDisplayName?: string; name?: string };

function resolveAppName(appid: number | string): string {
  try {
    const win = window as any;
    const all: AnyApp[] = win.appStore?.allApps || [];
    const id = Number(appid);
    const app = all.find((a) => Number(a.appid) === id);
    if (!app) return "";
    return app.display_name || app.strDisplayName || app.name || "";
  } catch {
    return "";
  }
}

/**
 * Detect the currently-playing game — reliably, for EVERY game (Steam titles and
 * non-Steam shortcuts added to Steam, e.g. undertaleyellow.exe).
 *
 * Primary: SteamClient.GameSessions.GetRunningGames() -> resolve App ID -> name.
 * Fallback: backend /proc process sniffing (for games launched outside Steam).
 */
export function useGameDetection(api: DeckTuneAPI) {
  const [game, setGame] = useState<GameInfo>({ name: "", process: "", source: "none" });
  const [checked, setChecked] = useState(false);
  const lastSteam = useRef("");

  useEffect(() => {
    let alive = true;

    const fromSteamClient = (): string => {
      try {
        const SteamClient = (window as any).SteamClient;
        if (!SteamClient?.GameSessions?.GetRunningGames) return "";
        const games = SteamClient.GameSessions.GetRunningGames();
        if (!Array.isArray(games) || games.length === 0) return "";
        const g = games[0];
        const appid = g?.nAppID ?? g?.nAppId ?? g?.appid ?? g?.unAppID;
        const name = appid != null ? resolveAppName(appid) : "";
        return name || "";
      } catch {
        return "";
      }
    };

    const run = async () => {
      const steamName = fromSteamClient();
      if (steamName && alive) {
        lastSteam.current = steamName;
        setGame({ name: steamName, process: steamName, source: "steam" });
        setChecked(true);
        return;
      }
      try {
        const g = await api.detectGame("");
        if (alive) {
          const resolved = steamName || g.name;
          if (resolved) {
            setGame({ name: resolved, process: g.process, source: resolved === steamName ? "steam" : g.source });
          } else {
            setGame({ name: "", process: "", source: "none" });
          }
          setChecked(true);
        }
      } catch (e) {
        if (alive) {
          setGame({ name: steamName || "", process: "", source: steamName ? "steam" : "none" });
          setChecked(true);
        }
      }
    };

    run();
    const iv = setInterval(run, 4000);
    return () => {
      alive = false;
      clearInterval(iv);
    };
  }, [api]);

  return { game, checked };
}
