#!/bin/sh
# Install one plugin, or all:   ./install.sh engineering | sidebar-tidy | all
set -eu
ROOT="$(cd "$(dirname "$0")" && pwd -P)"
H="${HERMES_HOME:-$HOME/.hermes}"

install_one() {
  case "$1" in
    engineering) sh "$ROOT/engineering/scripts/install.sh" ;;
    sidebar-tidy)
      mkdir -p "$H/desktop-plugins/sidebar-nav"
      cp "$ROOT/sidebar-tidy/plugin.js" "$H/desktop-plugins/sidebar-nav/plugin.js"
      echo "sidebar-tidy installed (Hermes Desktop picks it up in a few seconds)" ;;
    *) echo "unknown plugin: $1 (use: engineering, sidebar-tidy, all)" >&2; exit 1 ;;
  esac
}

[ $# -eq 1 ] || { echo "usage: ./install.sh engineering | sidebar-tidy | all" >&2; exit 1; }
if [ "$1" = all ]; then install_one engineering; install_one sidebar-tidy; else install_one "$1"; fi
