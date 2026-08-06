import { FC, useState } from "react";
import { Button } from "@decky/ui";
import { DTextField } from "./fields";
import { library, useLibrary } from "../lib/store";
import { player, usePlayerState } from "../lib/player";
import { TrackRow, FocusButton } from "./common";
import type { Playlist } from "../lib/types";

export const LibraryView: FC = () => {
  const { playlists, favorites } = useLibrary();
  const ps = usePlayerState();
  const [openId, setOpenId] = useState<string | null>(null);
  const [newName, setNewName] = useState("");
  const [creating, setCreating] = useState(false);

  const open: Playlist | null = openId ? playlists[openId] : null;

  const playPlaylist = (pl: Playlist, idx = 0) => player.playQueue(pl.tracks, idx);

  if (open) {
    return (
      <div>
        <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 12 }}>
          <Button onClick={() => setOpenId(null)} style={{ padding: "6px 10px" }}>
            ← Back
          </Button>
          <div style={{ fontSize: 18, fontWeight: 700, flex: 1 }}>{open.name}</div>
          <span className="dt-pill">{open.tracks.length} tracks</span>
          <Button
            style={{ padding: "6px 10px" }}
            onClick={() => {
              if (open.tracks.length) playPlaylist(open, 0);
            }}
          >
            ▶ Play all
          </Button>
        </div>

        {open.tracks.length === 0 ? (
          <div className="dt-empty">
            This playlist is empty. Play a song and use ➕ in the player bar to add it here.
          </div>
        ) : (
          open.tracks.map((t, i) => (
            <TrackRow
              key={t.id}
              track={t}
              index={i + 1}
              active={ps.track?.id === t.id}
              onClick={() => playPlaylist(open, i)}
              right={
                <Button
                  onClick={(e: any) => {
                    e.stopPropagation();
                    library.removeFromPlaylist(open.id, t.id);
                  }}
                  style={{ padding: "4px 8px", minWidth: 30, opacity: 0.8 }}
                >
                  ✕
                </Button>
              }
            />
          ))
        )}
      </div>
    );
  }

  return (
    <div>
      {creating ? (
        <div style={{ display: "flex", gap: 8, marginBottom: 16, alignItems: "center" }}>
          <DTextField
            className="dt-input"
            placeholder="Playlist name"
            value={newName}
            onChange={setNewName}
            onEnter={() => {
              const id = library.createPlaylist(newName || "New Playlist");
              setNewName("");
              setCreating(false);
              setOpenId(id);
            }}
          />
          <Button
            style={{ padding: "6px 12px" }}
            onClick={() => {
              const id = library.createPlaylist(newName || "New Playlist");
              setNewName("");
              setCreating(false);
              setOpenId(id);
            }}
          >
            Create
          </Button>
          <Button style={{ padding: "6px 10px" }} onClick={() => setCreating(false)}>
            Cancel
          </Button>
        </div>
      ) : (
        <FocusButton className="dt-block" onClick={() => setCreating(true)}>
          ➕ New playlist
        </FocusButton>
      )}

      <div className="dt-section">
        <h2 style={{ fontSize: 16, fontWeight: 700, margin: "0 0 10px 2px" }}>❤️ Favorites</h2>
        {favorites.length === 0 ? (
          <div className="dt-empty">Tap the 🤍 in the player bar to favorite songs.</div>
        ) : (
          favorites.map((t, i) => (
            <TrackRow
              key={t.id}
              track={t}
              index={i + 1}
              active={ps.track?.id === t.id}
              onClick={() => player.playQueue(favorites, i)}
              right={
                <Button
                  onClick={(e: any) => {
                    e.stopPropagation();
                    library.toggleFavorite(t);
                  }}
                  style={{ padding: "4px 8px", minWidth: 30, opacity: 0.8 }}
                >
                  ❤️
                </Button>
              }
            />
          ))
        )}
      </div>

      <div className="dt-section">
        <h2 style={{ fontSize: 16, fontWeight: 700, margin: "0 0 10px 2px" }}>📚 Playlists</h2>
        {Object.keys(playlists).length === 0 ? (
          <div className="dt-empty">No playlists yet. Create one to get started.</div>
        ) : (
          <div className="dt-grid">
            {Object.values(playlists).map((pl) => (
              <div key={pl.id} className="dt-card" onClick={() => setOpenId(pl.id)}>
                <div className="dt-art">
                  {pl.art ? (
                    <img src={pl.art} alt="" loading="lazy" />
                  ) : (
                    <div
                      style={{
                        width: "100%",
                        height: "100%",
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "center",
                        fontSize: 34,
                      }}
                    >
                      📚
                    </div>
                  )}
                  <div className="dt-playoverlay"><span style={{ fontSize: 26 }}>▶</span></div>
                </div>
                <div className="dt-tracktitle">{pl.name}</div>
                <div className="dt-trackartist">{pl.tracks.length} tracks</div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
