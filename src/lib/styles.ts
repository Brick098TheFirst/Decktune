// DeckTune styles injected as a <style> tag by the app (no CSS bundler needed).
// Layout is tuned for the Steam Deck Quick Access Menu (QAM) side panel:
// a self-contained full-height flex column, no fixed/absolute positioning that
// would escape the panel, and compact sizing for the ~360-480px panel width.
export const decktuneCss = String.raw`
.decktune-root {
  --dt-bg: #0e1117;
  --dt-card: #171a21;
  --dt-card-hover: #1f2430;
  --dt-accent: #66c0f4;
  --dt-text: #dcdedf;
  --dt-muted: #8f98a0;
  --dt-border: rgba(255, 255, 255, 0.08);
  --dt-radius: 10px;

  font-family: "Motiva Sans", "Segoe UI", system-ui, sans-serif;
  color: var(--dt-text);
  background: var(--dt-bg);

  /* fill the plugin panel exactly */
  box-sizing: border-box;
  width: 100%;
  height: 100%;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.decktune-root * { box-sizing: border-box; }

/* page content scrolls inside the Decky sidebar */
.dt-page {
  height: 100%;
  min-height: 0;
  overflow-y: auto;
  overflow-x: hidden;
  padding: 6px 8px 6px;
}

/* ---- tab rail (compact, fits narrow panel) ---- */
.dt-tabs {
  flex-shrink: 0;
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 4px;
  padding: 6px 6px 3px;
  border-bottom: 1px solid var(--dt-border);
}
.dt-tab {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 2px;
  background: transparent;
  border: 1px solid transparent;
  border-radius: 8px;
  color: var(--dt-muted);
  padding: 6px 2px;
  font-size: 10px;
  font-weight: 600;
  letter-spacing: 0.2px;
  cursor: pointer;
  transition: all 0.12s ease;
}
.dt-tab .dt-tabicon { font-size: 17px; line-height: 1; }
.dt-tab:hover { color: var(--dt-text); background: var(--dt-card); }
.dt-tab.active {
  color: var(--dt-text);
  background: var(--dt-card);
  border-color: var(--dt-accent);
}

/* ---- content scroll area ---- */
.dt-content {
  flex: 1 1 auto;
  min-height: 0;
  overflow-y: auto;
  overflow-x: hidden;
}
.dt-content .dt-pad {
  padding: 10px 10px 8px;
}

/* Fixed 3-column grid so Steam's gamepad focus nav is unambiguous:
   RIGHT moves to the next card in the row, DOWN moves to the next row.
   (auto-fill made the column count vary and confused the controller.) */
/* Fixed 3-column grid tuned for Decky QAM (~360-480px panel width).
   Keep cards compact so 3 columns fit without overflow. */
.dt-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 5px;
}

.dt-card {
  background: var(--dt-card);
  border-radius: var(--dt-radius);
  padding: 5px;
  border: 1px solid var(--dt-border);
  cursor: pointer;
  transition: background 0.15s ease, transform 0.1s ease;
}
.dt-card:hover { background: var(--dt-card-hover); }
.dt-card:active { transform: scale(0.97); }

.dt-art {
  position: relative;
  /* compact thumbnail — fits 3-column grid in ~360-480px QAM */
  width: 56px;
  height: 56px;
  margin: 0 auto 4px;
  border-radius: 6px;
  overflow: hidden;
  background: #22252c;
}
.dt-art img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}
.dt-art .dt-playoverlay {
  position: absolute; inset: 0;
  display: flex; align-items: center; justify-content: center;
  background: rgba(0, 0, 0, 0.45);
  opacity: 0; transition: opacity 0.15s ease;
}
.dt-card:hover .dt-playoverlay, .dt-card:focus .dt-playoverlay { opacity: 1; }
.dt-art .dt-badge {
  position: absolute; top: 4px; right: 4px;
  background: rgba(0, 0, 0, 0.7); border-radius: 5px;
  padding: 1px 4px; font-size: 9px;
}

.dt-tracktitle {
  font-size: 11px; font-weight: 600; line-height: 1.2;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}
.dt-trackartist {
  font-size: 9px; color: var(--dt-muted);
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}

.dt-row {
  display: flex; align-items: center; gap: 6px;
  padding: 5px; border-radius: 8px; cursor: pointer;
  transition: background 0.12s ease;
}
.dt-row:hover { background: rgba(255, 255, 255, 0.05); }
.dt-row.active { background: rgba(102, 192, 244, 0.12); }
.dt-row .dt-rowart {
  width: 34px; height: 34px; border-radius: 4px; object-fit: cover;
  background: #22252c; flex-shrink: 0;
}
.dt-row .dt-rowbody { flex: 1; min-width: 0; }

.dt-section { margin-bottom: 10px; }
.dt-section h2 {
  font-size: 12px; font-weight: 700; margin: 0 0 6px 2px;
  display: flex; align-items: center; gap: 6px;
}

.dt-search { width: 100%; margin-bottom: 8px; }

.dt-chiprow { display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 10px; }
.dt-chip {
  background: var(--dt-card); border: 1px solid var(--dt-border);
  border-radius: 999px; padding: 5px 10px; font-size: 11px;
  cursor: pointer; color: var(--dt-muted); transition: all 0.12s ease;
}
.dt-chip:hover { color: var(--dt-text); border-color: var(--dt-accent); }
.dt-chip.active {
  background: var(--dt-accent); color: #0e1117;
  border-color: var(--dt-accent); font-weight: 600;
}

.dt-banner {
  border-radius: var(--dt-radius); padding: 8px; margin-bottom: 8px;
  background: linear-gradient(135deg, rgba(26, 159, 255, 0.22), rgba(102, 192, 244, 0.08));
  border: 1px solid rgba(102, 192, 244, 0.3);
  display: flex; align-items: center; gap: 10px;
}
.dt-banner .dt-bannericon { font-size: 20px; }

.dt-muted { color: var(--dt-muted); font-size: 11px; }

.dt-btn {
  background: var(--dt-accent); color: #0e1117; border: none;
  border-radius: 7px; padding: 7px 12px; font-size: 12px; font-weight: 600;
  cursor: pointer; transition: filter 0.12s ease;
}
.dt-btn:hover { filter: brightness(1.1); }
.dt-btn.secondary { background: var(--dt-card); color: var(--dt-text); border: 1px solid var(--dt-border); }

.dt-empty { text-align: center; color: var(--dt-muted); padding: 16px 8px; font-size: 11px; }

.dt-pill {
  display: inline-flex; align-items: center; gap: 5px;
  background: var(--dt-card); border: 1px solid var(--dt-border);
  border-radius: 999px; padding: 3px 8px; font-size: 10px; color: var(--dt-muted);
}

.dt-spin {
  display: inline-block; width: 12px; height: 12px;
  border: 2px solid rgba(255, 255, 255, 0.2); border-top-color: var(--dt-accent);
  border-radius: 50%; animation: dtspin 0.8s linear infinite;
}
@keyframes dtspin { to { transform: rotate(360deg); } }

.dt-input {
  width: 100%; box-sizing: border-box;
  background: var(--dt-card); border: 1px solid var(--dt-border);
  border-radius: 7px; color: var(--dt-text); padding: 7px 10px;
  font-size: 12px; outline: none;
}
.dt-input:focus { border-color: var(--dt-accent); }
.dt-input::placeholder { color: var(--dt-muted); }

/* ---- player bar (normal flow, bottom of panel — NOT fixed) ---- */
.dt-playerbar {
  flex-shrink: 0;
  width: 100%;
  background: rgba(14, 17, 23, 0.97);
  border-top: 1px solid var(--dt-border);
  padding: 8px 10px;
}
.dt-playerbar .dt-pb-top { display: flex; align-items: center; gap: 8px; }
.dt-playerbar .dt-pb-art {
  width: 36px; height: 36px; border-radius: 5px; object-fit: cover;
  background: #22252c; flex-shrink: 0;
}
.dt-playerbar .dt-pb-meta { flex: 1; min-width: 0; }
.dt-playerbar .dt-pb-btns { display: flex; align-items: center; gap: 4px; flex-shrink: 0; }
.dt-pb-btn {
  background: transparent; border: none; color: var(--dt-text);
  font-size: 16px; line-height: 1; padding: 4px 6px; cursor: pointer;
  border-radius: 6px;
}
.dt-pb-btn:hover { background: rgba(255,255,255,0.08); }
.dt-pb-btn.primary { color: var(--dt-accent); }
.dt-pb-btn.dim { opacity: 0.55; }
.dt-pb-progress { margin-top: 6px; }
.dt-progress {
  position: relative; height: 3px; background: rgba(255, 255, 255, 0.12);
  border-radius: 999px; cursor: pointer;
}
.dt-progress > div {
  position: absolute; left: 0; top: 0; bottom: 0;
  border-radius: 999px; background: var(--dt-accent);
}
.dt-pb-times {
  display: flex; justify-content: space-between; margin-top: 2px;
  color: var(--dt-muted); font-size: 9px;
}

/* popover for add-to-playlist */
.dt-popover {
  position: absolute;
  bottom: 66px; left: 8px; right: 8px;
  z-index: 1001;
  background: #171a21;
  border: 1px solid rgba(255,255,255,0.12);
  border-radius: 10px;
  padding: 6px;
  box-shadow: 0 8px 24px rgba(0,0,0,0.5);
}
.dt-playerbar-wrap { position: relative; flex-shrink: 0; }

/* controller focus ring */
.dt-focused, .dt-tab-focused {
  box-shadow: 0 0 0 2px var(--dt-accent);
  border-radius: 8px;
  outline: none;
}
.dt-tab-focused { background: var(--dt-card); }

.dt-block { width: 100%; text-align: center; }

/* ---- Now Playing section ---- */
.dt-np { display: flex; flex-direction: column; align-items: center; text-align: center; }
.dt-np-art {
  width: 100%;
  max-width: 150px;
  aspect-ratio: 1;
  border-radius: 12px;
  overflow: hidden;
  background: #22252c;
  margin: 4px auto 10px;
  box-shadow: 0 8px 30px rgba(0,0,0,0.5);
}
.dt-np-art img { width: 100%; height: 100%; object-fit: cover; display: block; }
.dt-np-title { font-size: 16px; font-weight: 700; line-height: 1.2; padding: 0 6px; }
.dt-np-artist { font-size: 12px; color: var(--dt-muted); margin-top: 2px; }
.dt-np-controls {
  display: flex; align-items: center; gap: 6px;
  margin-top: 12px; justify-content: center;
}
.dt-np-btn {
  background: var(--dt-card); border: 1px solid var(--dt-border);
  border-radius: 8px; color: var(--dt-text);
  font-size: 16px; line-height: 1; padding: 8px 10px; cursor: pointer;
}
.dt-np-btn.big { font-size: 20px; padding: 10px 16px; }
.dt-np-btn.primary { color: var(--dt-accent); border-color: var(--dt-accent); }
.dt-np-btn.dim { opacity: 0.55; }
.dt-np-btn:hover { background: var(--dt-card-hover); }
.dt-np-volume { display: flex; align-items: center; gap: 8px; width: 100%; margin-top: 12px; }
.dt-np-volume input { flex: 1; }
.dt-np-queue-row {
  display: flex; align-items: center; gap: 10px;
  padding: 5px 6px; border-radius: 6px; font-size: 12px;
}

/* credit footer + easter egg */
.dt-credit { cursor: pointer; user-select: none; }
.dt-credit:hover { color: var(--dt-text); }
.dt-boom {
  position: absolute; top: -4px; left: 0; right: 0; height: 0;
  pointer-events: none;
}
.dt-boom span { position: absolute; font-size: 16px; color: var(--dt-accent); animation: dtboom 0.7s ease-out forwards; opacity: 0; }
.dt-boom .dt-boom-p1 { animation-delay: 0s; }
.dt-boom .dt-boom-p2 { animation-delay: 0.05s; }
.dt-boom .dt-boom-p3 { animation-delay: 0.1s; }
@keyframes dtboom {
  0% { transform: translateY(0) scale(0.4); opacity: 1; }
  100% { transform: translateY(-26px) scale(1.5); opacity: 0; }
}
`;
