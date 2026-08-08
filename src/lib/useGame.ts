import { useEffect, useRef, useState } from "react";
import { Router } from "@decky/ui";
import { DeckTuneAPI } from "./api";
import type { GameInfo } from "./types";

type RunningCandidate = {
  name: string;
  appid: number;
};

const EMPTY_GAME: GameInfo = { name: "", process: "", source: "none", appid: 0 };
const EMPTY_GRACE_MS = 8_000;
const GENERIC_LAUNCHERS = new Set([
  "retroarch", "dolphin", "dolphin emu", "dolphin emulator", "pcsx2", "rpcs3", "cemu", "yuzu",
  "suyu", "ryujinx", "duckstation", "xemu", "mgba", "melonds", "citra", "ppsspp",
  "heroic", "heroic games launcher", "lutris", "bottles",
]);

function numericAppId(value: unknown): number {
  const parsed = Number(value);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : 0;
}

/** Resolve an app name from Steam's local collection when an overview is still hydrating. */
function collectionName(appid: number): string {
  if (!appid) return "";
  try {
    const collection = (window as any).collectionStore?.allGamesCollection?.allApps;
    if (!collection) return "";
    const values = Array.isArray(collection)
      ? collection
      : typeof collection[Symbol.iterator] === "function"
        ? Array.from(collection)
        : [];
    for (const app of values as any[]) {
      if (numericAppId(app?.appid ?? app?.nAppID) === appid) {
        const name = app?.display_name ?? app?.strDisplayName ?? app?.strAppName;
        if (typeof name === "string" && name.trim()) return name.trim();
      }
    }
  } catch {
    // Steam stores differ between client builds; every access is optional.
  }
  return "";
}

function coerceApp(app: any): RunningCandidate | null {
  if (!app) return null;
  const appid = numericAppId(app.appid ?? app.nAppID);
  const display = app.display_name ?? app.strDisplayName ?? app.strAppName ?? "";
  const name = (typeof display === "string" ? display.trim() : "") || collectionName(appid);
  if (!name && !appid) return null;
  return { name: name || String(appid), appid };
}

function isGenericLauncher(name: string): boolean {
  const normalized = name.toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
  return GENERIC_LAUNCHERS.has(normalized) || normalized.endsWith(" emulator");
}

function sameGame(a: GameInfo, b: GameInfo): boolean {
  return (
    a.name === b.name &&
    a.process === b.process &&
    a.source === b.source &&
    (a.appid || 0) === (b.appid || 0) &&
    (a.pid || 0) === (b.pid || 0)
  );
}

/**
 * Detect the foreground game through independent, ordered evidence layers:
 *
 *  1. Router.MainRunningApp / SteamUIStore.MainRunningApp (foreground authority)
 *  2. the specific AppID from Steam lifetime notifications + collectionStore
 *  3. Router.RunningApps only when it is unambiguous (it is not launch ordered)
 *  4. Steam focus-change executable hint
 *  5. backend appmanifest, shortcuts.vdf, Proton env, emulator ROM, and /proc scan
 *
 * Empty Router readings are held briefly because Steam rehydrates these stores
 * asynchronously after plugin-loader restarts and while changing focus.
 */
export function useGameDetection(api: DeckTuneAPI) {
  const [game, setGame] = useState<GameInfo>(EMPTY_GAME);
  const [checked, setChecked] = useState(false);
  const lifetimeUnsub = useRef<(() => void) | null>(null);
  const focusUnsub = useRef<(() => void) | null>(null);

  useEffect(() => {
    let alive = true;
    let inFlight = false;
    let latestLifetimeAppId = 0;
    let focusProcessHint = "";
    let lastGood: GameInfo = EMPTY_GAME;
    let lastGoodAt = 0;
    const delayedPolls = new Set<ReturnType<typeof setTimeout>>();

    const publish = (next: GameInfo, remember = true) => {
      if (!alive) return;
      if (next.name && remember) {
        lastGood = next;
        lastGoodAt = Date.now();
      }
      setGame((previous) => (sameGame(previous, next) ? previous : next));
      setChecked(true);
    };

    const listRunning = (): any[] => {
      try {
        const raw = (Router as any)?.RunningApps ?? (window as any).SteamUIStore?.RunningApps;
        if (Array.isArray(raw)) return raw;
        if (raw && typeof raw[Symbol.iterator] === "function") return Array.from(raw);
      } catch {
        // no running-app surface on this Steam client build
      }
      return [];
    };

    const fromSteam = (): RunningCandidate | null => {
      try {
        const main = coerceApp(
          (Router as any)?.MainRunningApp ?? (window as any).SteamUIStore?.MainRunningApp
        );
        if (main) return main;
      } catch {
        // Router can be absent briefly during Steam UI hydration.
      }

      const running = listRunning().map(coerceApp).filter(Boolean) as RunningCandidate[];
      if (latestLifetimeAppId) {
        const notified = running.find((app) => app.appid === latestLifetimeAppId);
        if (notified) return notified;
        const name = collectionName(latestLifetimeAppId);
        if (name) return { name, appid: latestLifetimeAppId };
      }
      // RunningApps is a membership set whose order changes with focus. Never
      // pick its first item when multiple games/apps are present.
      return running.length === 1 ? running[0] : null;
    };

    const poll = async () => {
      if (!alive || inFlight) return;
      inFlight = true;
      try {
        const steam = fromSteam();
        if (steam && !isGenericLauncher(steam.name)) {
          // Publish real game names immediately. Generic emulator/launcher names
          // wait for backend ROM/process resolution so they never trigger a
          // spurious "Dolphin Emulator OST" load between polls.
          publish({
            name: steam.name,
            process: focusProcessHint,
            source: "steam",
            appid: steam.appid,
            confidence: 1,
            detector_source: "router",
          });
        }

        let detected: GameInfo | null = null;
        try {
          detected = await api.detectGame(
            steam?.name || "",
            steam?.appid || latestLifetimeAppId || 0,
            focusProcessHint
          );
        } catch {
          detected = null;
        }
        if (!alive) return;

        if (detected?.name) {
          publish(detected);
        } else if (!steam || isGenericLauncher(steam.name)) {
          if (lastGood.name && Date.now() - lastGoodAt < EMPTY_GRACE_MS) {
            publish(lastGood, false);
          } else {
            publish(EMPTY_GAME);
          }
        }
      } finally {
        inFlight = false;
        if (alive) setChecked(true);
      }
    };

    const schedulePoll = (delay: number) => {
      const timer = setTimeout(() => {
        delayedPolls.delete(timer);
        void poll();
      }, delay);
      delayedPolls.add(timer);
    };

    try {
      const steamClient = (window as any).SteamClient;
      const handle = steamClient?.GameSessions?.RegisterForAppLifetimeNotifications?.(
        (notification: any) => {
          const appid = numericAppId(notification?.unAppID);
          if (notification?.bRunning) {
            latestLifetimeAppId = appid;
          } else if (!appid || appid === latestLifetimeAppId) {
            latestLifetimeAppId = 0;
            focusProcessHint = "";
            lastGoodAt = 0; // a real stop event should not receive empty grace
          }
          // The event fires before MainRunningApp/collectionStore always hydrate.
          schedulePoll(notification?.bRunning ? 250 : 600);
          schedulePoll(notification?.bRunning ? 1_500 : 2_000);
        }
      );
      lifetimeUnsub.current = () => {
        try { handle?.unregister?.(); } catch { /* ignore */ }
      };
    } catch {
      // Event API is optional; steady polling remains active.
    }

    try {
      const steamClient = (window as any).SteamClient;
      const handle = steamClient?.System?.UI?.RegisterForFocusChangeEvents?.((event: any) => {
        const focused = event?.focusedApp ?? event;
        const executable = typeof focused?.strExeName === "string" ? focused.strExeName.trim() : "";
        const isInfrastructure = /(?:steamwebhelper|gamescope|mangoapp|gameoverlay|plasmashell|explorer\.exe)$/i.test(executable);
        if (executable && !isInfrastructure) {
          focusProcessHint = executable;
          const appid = numericAppId(focused?.appid ?? focused?.nAppId);
          if (appid) latestLifetimeAppId = appid;
          schedulePoll(100);
        } else if (isInfrastructure && !fromSteam()) {
          focusProcessHint = "";
        }
      });
      focusUnsub.current = () => {
        try { handle?.unregister?.(); } catch { /* ignore */ }
      };
    } catch {
      // Focus API differs across Steam builds and is only an enhancement.
    }

    void poll();
    const interval = setInterval(() => void poll(), 3_000);

    return () => {
      alive = false;
      clearInterval(interval);
      delayedPolls.forEach(clearTimeout);
      delayedPolls.clear();
      lifetimeUnsub.current?.();
      focusUnsub.current?.();
      lifetimeUnsub.current = null;
      focusUnsub.current = null;
    };
  }, [api]);

  return { game, checked };
}
