#!/bin/sh
# Install or update the Engineering plugin on this Mac:
#   1. orch CLI (uv tool)          2. backend add-on (~/.hermes/plugins/orch)
#   3. Engineering screen (~/.hermes/desktop-plugins/orch)   4. Hermes skill
# Restart Hermes Desktop afterwards so the backend add-on loads.
set -eu
SRC="$(cd "$(dirname "$0")/.." && pwd -P)"
H="${HERMES_HOME:-$HOME/.hermes}"

command -v uv >/dev/null || { echo "uv is required: https://docs.astral.sh/uv/" >&2; exit 1; }
[ -d "$H" ] || { echo "Hermes home not found at $H (install Hermes first)" >&2; exit 1; }

uv tool install --force --reinstall "$SRC" >/dev/null 2>&1
echo "1. CLI: $(command -v orch || echo '~/.local/bin/orch (add ~/.local/bin to PATH)')"

mkdir -p "$H/plugins/orch/dashboard"
cp "$SRC/hermes-plugin/orch/dashboard/plugin_api.py" "$SRC/hermes-plugin/orch/dashboard/manifest.json" "$H/plugins/orch/dashboard/"
echo "$SRC" > "$H/plugins/orch/dashboard/orch_src.txt"
rm -rf "$H/plugins/orch/dashboard/__pycache__"
echo "2. backend add-on: $(grep -c '@router' "$H/plugins/orch/dashboard/plugin_api.py") routes"

mkdir -p "$H/desktop-plugins/orch"
cp "$SRC/desktop-plugin/orch/plugin.js" "$H/desktop-plugins/orch/plugin.js"
echo "3. Engineering screen installed"

SK="$H/skills/autonomous-ai-agents/orch"
mkdir -p "$SK" && cp "$SRC/skill/orch/SKILL.md" "$SK/SKILL.md"
echo "4. skill: $SK/SKILL.md"

if ! grep -Eq '^[[:space:]]+- orch[[:space:]]*$' "$H/config.yaml" 2>/dev/null; then
  echo
  echo "One manual step: enable the backend add-on in $H/config.yaml:"
  echo "  plugins:"
  echo "    enabled:"
  echo "      - orch"
fi
echo "Then restart Hermes Desktop."
