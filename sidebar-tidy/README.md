# Sidebar tidy (Hermes Desktop plugin, id `sidebar-nav`)

Collapses the top sidebar navigation to its first three rows with a "More (n)" / "Less" toggle, and lets
you reorder rows by dragging the row itself (a plain click still opens it), or its ⠿ grip, or with
ArrowUp/ArrowDown on a focused grip. "New session" moves by its grip only (dragging that row is the
app's own split gesture). The page you are on always stays visible. Order + expanded state persist in plugin
storage; disabling the plugin restores the stock sidebar.

Install: `../install.sh sidebar-tidy` (copies `plugin.js` to `~/.hermes/desktop-plugins/sidebar-nav/`).
Tests: `node --test test/`.
Limit: DOM-only (the core sidebar has no ordering API). It targets the stable
`data-tour="sidebar-nav-<id>"` hooks; if an app update renames them, the plugin silently does nothing.
