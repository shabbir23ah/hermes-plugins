# hermes-plugins

Plugins for [Hermes](https://github.com/NousResearch/hermes-agent) Desktop. Each folder is independent —
install only what you want.

| Plugin | What it does | Status |
|---|---|---|
| [engineering](engineering/) | An engineering team inside Hermes: general expert roles (dev, audit, qa) run by any harness — Codex, Devin or Claude via Hermes — through a pipeline per project, on a Kanban board per project. Hermes plans and accepts; workers build, review and test. | beta, macOS |
| [sidebar-tidy](sidebar-tidy/) | Collapses the top sidebar navigation to three rows ("More / Less") and lets you reorder rows by dragging. | experimental |

## Install

```sh
git clone https://github.com/shabbir23ah/hermes-plugins.git
cd hermes-plugins
./install.sh engineering      # or: ./install.sh sidebar-tidy   |   ./install.sh all
```

Requirements: Hermes Desktop, macOS, [uv](https://docs.astral.sh/uv/), Python 3.11+, git.
The engineering plugin also needs the worker CLIs you want to use (`codex`, `devin`) signed in.

## Compatibility

These plugins use Hermes' plugin interfaces, which can change between Hermes releases. `sidebar-tidy`
reads the sidebar's DOM directly; if an update breaks it, the plugin does nothing and the stock sidebar
remains. Tested with Hermes v0.21.

## License

MIT — see [LICENSE](LICENSE).
