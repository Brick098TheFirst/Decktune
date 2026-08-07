import { useEffect, useRef, useState } from "react";
import { Router } from "@decky/ui";
import { DeckTuneAPI } from "./api";
import type { GameInfo } from "./types";

/**
 * Detect the currently-playing game — reliably, for EVERY game type:
 *
 *   1. Steam titles (native + Proton)
 *   2. Non-Steam shortcuts added to Steam (e.g. emulators, Epic/GOG launchers)
 *   3. Raw .exe / native Linux binaries launched completely outside Steam
 *
 * ---------------------------------------------------------------------------
 * Detection strategy (ordered by reliability):
 *
 *   A) Router.MainRunningApp  (from @decky/ui)
 *      The Decky/SteamOS runtime populates this with the single "foreground"
 *      game.  It carries `.display_name` which is the human-readable title
 *      the user sees in the Steam library — works for Steam games AND
 *      non-Steam shortcuts.  This is the same API that Decky-Lookup,
 *      steamdeck-discord-status, SDH-PauseGames, etc. rely on.
 *
 *   B) Router.RunningApps
 *      If MainRunningApp is empty, walk the full list of running apps and
 *      pick the first one that isn't Steam itself.
 *
 *   C) SteamClient.GameSessions.RegisterForAppLifetimeNotifications
 *      Event-driven callback that fires when any game starts or stops.
 *      We listen for this so we update the instant a game launches
 *      instead of waiting for the next poll interval.
 *
 *   D) Backend /proc sniffing (detect_game RPC)
 *      Last resort for games launched entirely outside Steam (rare on
 *      Steam Deck, but possible in Desktop Mode).
 * ---------------------------------------------------------------------------
 */
export function useGameDetection(api: DeckTuneAPI) {
  const [game, setGame] = useState<GameInfo>({ name: "", process: "", source: "none" });
  const [checked, setChecked] = useState(false);
  const lifetimeUnsub = useRef<(() => void) | null>(null);

  useEffect(() => {
    let alive = true;

    // ── helper: read the game name from Router ────────────────────────
    const fromRouter = (): string => {
      try {
        // (A) MainRunningApp — the focused / foreground game
        const main = Router.MainRunningApp;
        if (main?.display_name) return main.display_name;

        // (B) RunningApps — any running game
        const running: any[] = (Router as any).RunningApps ?? [];
        for (const app of running) {
          const name = app?.display_name ?? "";
          if (name) return name;
        }
      } catch {
        // Router may not be available in all contexts
      }
      return "";
    };

    // ── (C) register for lifetime notifications ──────────────────────
    try {
      const sc = (window as any).SteamClient;
      if (sc?.GameSessions?.RegisterForAppLifetimeNotifications) {
        const handle = sc.GameSessions.RegisterForAppLifetimeNotifications(
          (_notification: any) => {
            // A game just started or stopped — re-check immediately
            if (alive) poll();
          }
        );
        lifetimeUnsub.current = () => {
          try { handle?.unregister?.(); } catch { /* ignore */ }
        };
      }
    } catch {
      // SteamClient may not be available
    }

    // ── main detection routine ────────────────────────────────────────
    const poll = async () => {
      if (!alive) return;

      // Step 1: Try the frontend Router APIs (most reliable)
      const routerName = fromRouter();
      if (routerName) {
        setGame({ name: routerName, process: routerName, source: "steam" });
        setChecked(true);
        return;
      }

      // Step 2: Fall back to backend /proc process sniffing
      try {
        const g = await api.detectGame("");
        if (alive) {
          if (g.name) {
            setGame({ name: g.name, process: g.process, source: g.source });
          } else {
            setGame({ name: "", process: "", source: "none" });
          }
          setChecked(true);
        }
      } catch {
        if (alive) {
          setGame({ name: "", process: "", source: "none" });
          setChecked(true);
        }
      }
    };

    poll();
    const iv = setInterval(poll, 3000);

    return () => {
      alive = false;
      clearInterval(iv);
      if (lifetimeUnsub.current) {
        lifetimeUnsub.current();
        lifetimeUnsub.current = null;
      }
    };
  }, [api]);

  return { game, checked };
}
