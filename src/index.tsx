import { definePlugin } from "@decky/api";
import { staticClasses, Focusable } from "@decky/ui";
import { useEffect, useState, FC } from "react";
import { decktuneCss } from "./lib/styles";

import { DeckTuneAPI } from "./lib/api";
import { library } from "./lib/store";
import { PlayerHost } from "./components/PlayerBar";
import { NowPlayingView } from "./components/NowPlayingView";
import { HomeView } from "./components/HomeView";
import { SearchView } from "./components/SearchView";
import { LibraryView } from "./components/LibraryView";
import { GameView } from "./components/GameView";
import { SettingsView } from "./components/SettingsView";

const api = new DeckTuneAPI();

interface Page {
  id: string;
  title: string;
  icon: string;
  render: FC;
}

const PAGES: Page[] = [
  { id: "now", title: "Now", icon: "▶️", render: () => <NowPlayingView /> },
  { id: "home", title: "Home", icon: "🏠", render: () => <HomeView api={api} /> },
  { id: "search", title: "Search", icon: "🔍", render: () => <SearchView api={api} /> },
  { id: "games", title: "Games", icon: "🎮", render: () => <GameView api={api} /> },
  { id: "library", title: "Library", icon: "📚", render: LibraryView },
  { id: "settings", title: "Settings", icon: "⚙️", render: () => <SettingsView api={api} /> },
];

/** The "old", compact tab-rail layout (renders without squashing inside the QAM).
 *  Tabs are wrapped in Focusable so the controller can still navigate them. */
function DeckTuneApp() {
  const [page, setPage] = useState("home");
  const active = PAGES.find((p) => p.id === page) || PAGES[0];
  const ActiveContent = active.render;

  useEffect(() => {
    library.attach(api);
    library.load();
  }, []);

  return (
    <div className="decktune-root">
      <style>{decktuneCss}</style>

      {/* tab rail */}
      <div className="dt-tabs">
        {PAGES.map((p) => (
          <Focusable
            key={p.id}
            className={`dt-tab ${p.id === page ? "active" : ""}`}
            onActivate={() => setPage(p.id)}
            onClick={() => setPage(p.id)}
            focusClassName="dt-focused"
          >
            <span className="dt-tabicon">{p.icon}</span>
            <span>{p.title}</span>
          </Focusable>
        ))}
      </div>

      {/* content */}
      <div className="dt-content">
        <div className="dt-pad">
          <ActiveContent />
        </div>
      </div>

      {/* bottom player (normal flow, stays inside panel) */}
      <PlayerHost api={api} />
    </div>
  );
}

export default definePlugin(() => {
  return {
    name: "DeckTune",
    titleView: <div className={staticClasses.Title}>DeckTune</div>,
    content: <DeckTuneApp />,
    icon: <span>🎵</span>,
    onDismount() {
      // Playback continues via the global engine; nothing to tear down.
    },
  };
});
