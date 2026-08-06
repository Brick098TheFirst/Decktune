import { useEffect, useRef, useState } from "react";
import { DeckTuneAPI } from "./api";
import type { GameInfo } from "./types";

/**
 * Resolve the currently-playing game.
 *  1. Try decky's useCurrentGame (Steam-tracked games, incl. non-Steam shortcuts).
 *  2. Fall back to / augment with the backend's /proc process sniffer so raw
 *     .exe games (e.g. undertaleyellow.exe outside Steam) are caught too.
 */
export function useGameDetection(api: DeckTuneAPI, steamName?: string) {
  const [game, setGame] = useState<GameInfo>({ name: "", process: "", source: "none" });
  const [checked, setChecked] = useState(false);
  const steamRef = useRef(steamName || "");
  steamRef.current = steamName || "";

  useEffect(() => {
    let alive = true;
    const run = async () => {
      try {
        const g = await api.detectGame(steamRef.current);
        if (alive) {
          setGame(g);
          setChecked(true);
        }
      } catch (e) {
        if (alive) {
          setGame({ name: steamRef.current, process: "", source: "steam" });
          setChecked(true);
        }
      }
    };
    run();
    // Re-sniff periodically so launching a game while DeckTune is open is picked up.
    const iv = setInterval(run, 8000);
    return () => {
      alive = false;
      clearInterval(iv);
    };
  }, [api]);

  return { game, checked };
}
