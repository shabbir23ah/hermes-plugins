#!/bin/sh
# Rebuild plugin.js from src/plugin.jsx (+ src/api.js, src/logic.js, src/views/*.jsx). Uses the esbuild
# already installed with the Hermes app source (read-only use; nothing is written there).
set -e
cd "$(dirname "$0")"
ESBUILD="${ESBUILD:-$HOME/.hermes/hermes-agent/node_modules/.bin/esbuild}"

"$ESBUILD" src/plugin.jsx \
  --bundle --format=esm --jsx=automatic --target=es2022 \
  --external:@hermes/plugin-sdk --external:react --external:react/jsx-runtime \
  --legal-comments=none \
  --outfile=plugin.js.tmp
# Copy in place (keeps the inode the app's file watcher is attached to), then drop the temp.
cat plugin.js.tmp > plugin.js
rm -f plugin.js.tmp

bad=$(grep -oE 'from "[^"]+"' plugin.js | sort -u | grep -vxE 'from "(@hermes/plugin-sdk|react|react/jsx-runtime)"' || true)
if [ -n "$bad" ]; then echo "unexpected imports in plugin.js: $bad" >&2; exit 1; fi
size=$(wc -c < plugin.js | tr -d ' ')
if [ "$size" -ge 524288 ]; then echo "plugin.js too large: $size bytes" >&2; exit 1; fi
echo "built plugin.js ($size bytes)"
