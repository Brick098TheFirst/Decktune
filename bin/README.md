# Bundled yt-dlp distributions

DeckTune probes these at runtime instead of assuming that an existing file can execute:

- `yt-dlp` — the original self-contained DeckTune executable, retained for SteamOS installations whose system Python/OpenSSL is unusable.
- `yt-dlp-py` — unmodified platform-independent zipapp built from official yt-dlp tag `2026.07.04` (commit `fdec00e0bf530dc6c3cc7b1dd780e95d9ae460e9`). It uses Decky's running Python interpreter and avoids the self-contained build's glibc requirement.

- `qjs` — stripped x86_64 QuickJS `2026-06-04`, used by yt-dlp's bundled EJS solver. This is needed for reliable YouTube challenge solving on current YouTube. It is runtime-probed (and safely omitted when incompatible). Built from commit `04be246001599f5995fa2f2d8c91a0f198d3f34c` and stripped.

SHA-256:

```text
f1de0e9762763d0251b3f2423c8758bf3ef91645ccee8921bab302ab11ea7e70  yt-dlp-py
a3a27652ab0159683431ad388eec7d1ba9df802c0cc475f0f1d98e7820805051  qjs
```

Reproduction:

```bash
git clone --depth 1 --branch 2026.07.04 https://github.com/yt-dlp/yt-dlp.git
cd yt-dlp
make yt-dlp

git clone https://github.com/bellard/quickjs.git
cd quickjs
make qjs
strip qjs
```

yt-dlp is dedicated to the public domain under The Unlicense. Upstream: <https://github.com/yt-dlp/yt-dlp>.

QuickJS is Copyright Fabrice Bellard and Charlie Gordon and is distributed under the MIT License. Upstream: <https://github.com/bellard/quickjs>.

Full third-party notices are retained as `LICENSE.yt-dlp`, `LICENSE.yt-dlp-ejs`, `LICENSE.quickjs`, `LICENSE.astring`, and `LICENSE.meriyah`.
