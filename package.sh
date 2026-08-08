#!/usr/bin/env bash
# Assemble the Decky Loader release .zip for DeckTune (GitHub release artifact).
#
# Usage:
#   ./package.sh                 # builds frontend, then produces release/decktune-vX.Y.Z.zip
#   SKIP_BUILD=1 ./package.sh    # skip the frontend build (use existing dist/)
#
# Layout (no README — that lives in the GitHub repo, not the plugin bundle):
#   decktune/
#     plugin.json
#     package.json
#     main.py
#     soundtrack.py
#     game_detection.py
#     LICENSE
#     README.md
#     dist/index.js
#     bin/yt-dlp            (self-contained yt-dlp binary)
#     bin/yt-dlp-py         (portable Python fallback)
#     bin/qjs               (YouTube EJS runtime)
#     defaults/
set -euo pipefail
cd "$(dirname "$0")"

VERSION=$(node -p "require('./package.json').version")
PLUGIN="decktune"
# Release label for the artifact filename (e.g. 0.1-alpha).
# Default is used when RELEASE_LABEL is unset; pass RELEASE_LABEL="" for no label.
RELEASE_LABEL="${RELEASE_LABEL-0.3-alpha}"
if [ -n "${RELEASE_LABEL}" ]; then
  OUT="release/${PLUGIN}-${RELEASE_LABEL}.zip"
else
  OUT="release/${PLUGIN}.zip"
fi

if [ "${SKIP_BUILD:-0}" != "1" ]; then
  echo ">> Building frontend..."
  pnpm run build
fi

rm -rf release build
mkdir -p build/${PLUGIN}

echo ">> Copying files..."
cp -r plugin.json package.json main.py soundtrack.py game_detection.py LICENSE README.md build/${PLUGIN}/
mkdir -p build/${PLUGIN}/dist
cp dist/index.js build/${PLUGIN}/dist/index.js
# ship bundled self-contained yt-dlp binary (bundles its own Python + OpenSSL)
mkdir -p build/${PLUGIN}/bin build/${PLUGIN}/defaults
cp -r bin/. build/${PLUGIN}/bin/
cp -r defaults/. build/${PLUGIN}/defaults/
chmod +x build/${PLUGIN}/bin/yt-dlp build/${PLUGIN}/bin/yt-dlp-py build/${PLUGIN}/bin/qjs 2>/dev/null || true

echo ">> Zipping..."
mkdir -p release
(cd build && zip -r ../${OUT} ${PLUGIN})
rm -rf build
echo ">> Created ${OUT}"
