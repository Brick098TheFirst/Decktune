import { FC, useState } from "react";
import { Focusable } from "@decky/ui";
import { DTextField } from "./fields";
import { DeckTuneAPI } from "../lib/api";
import { player } from "../lib/player";
import { TrackCard, FocusButton, SectionTitle } from "./common";
import type { Track } from "../lib/types";

const SUGGESTIONS = [
  "undertale ost",
  "celeste soundtrack",
  "hollow knight ost",
  "final fantasy piano",
  "lofi beats to relax",
  "cave story remastered",
  "orchestral game music",
];

export const SearchView: FC<{ api: DeckTuneAPI }> = ({ api }) => {
  const [query, setQuery] = useState("");
  const [songs, setSongs] = useState<Track[]>([]);
  const [loading, setLoading] = useState(false);
  const [searched, setSearched] = useState(false);

  const doSearch = async (q: string) => {
    const term = q.trim();
    if (!term) return;
    setLoading(true);
    setSearched(true);
    try {
      const s = await api.searchSongs(term, 30);
      setSongs(s);
    } catch (e) {
      setSongs([]);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div>
      <DTextField
        className="dt-search"
        placeholder="Search songs, artists, albums…"
        value={query}
        focusOnMount
        onChange={setQuery}
        onEnter={() => doSearch(query)}
      />
      <Focusable>
        <FocusButton onClick={() => doSearch(query)} disabled={loading}>
          {loading ? <span className="dt-spin" /> : "Search"}
        </FocusButton>
      </Focusable>

      <div className="dt-chiprow" style={{ marginTop: 14 }}>
        {SUGGESTIONS.map((s) => (
          <span key={s} className="dt-chip" onClick={() => {
            setQuery(s);
            doSearch(s);
          }}>
            {s}
          </span>
        ))}
      </div>

      {loading ? (
        <div className="dt-empty">Searching…</div>
      ) : !searched ? (
        <div className="dt-empty">Search for a song, artist or album.</div>
      ) : songs.length === 0 ? (
        <div className="dt-empty">No songs found. Try a different search.</div>
      ) : (
        <div className="dt-section">
          <SectionTitle icon="🎵">Songs</SectionTitle>
          <div className="dt-grid">
            {songs.map((t) => (
              <TrackCard
                key={t.id}
                track={t}
                onPlay={() => player.playQueue(songs, songs.indexOf(t))}
              />
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
