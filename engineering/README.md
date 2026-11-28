# Engineering — an engineering team inside Hermes

Hermes is the CTO: it plans with you, writes each task, answers worker questions and accepts the result.
The work is done by **general expert roles** you define once and reuse on every project:

| Role | Default worker | Access | Job |
|---|---|---|---|
| `dev` | Codex | can edit its own git worktree | implements exactly the task's brief |
| `audit` | Claude (Sonnet) via Hermes | read-only | checks the diff against the brief and plan |
| `qa` | Codex | can run checks, cannot change code | runs the task's test commands, verifies every criterion |

Any role can use any harness (`codex`, `devin`, `hermes`, or a custom `command`) and any model — switch from
the UI. A role change is a draft until you approve it.

## How a task runs

```
New task (title, acceptance criteria, pipeline, a brief per stage)
  → dev → audit → qa         each in a clean, sandboxed session with only its own brief
  → Review                   every approval is bound to the exact commit
  → Accept                   by you or Hermes; nothing is pushed or merged
```

- **Stage briefs** say what each role must do on *this* task: plain text, or a section of a markdown file in
  the repo (`docs/plans/x.md#todo-3`), read at the task's starting commit so it cannot change mid-task.
  `qa`'s brief carries the exact test commands.
- **Rules** per project: forbidden paths, protected branches, max changed files, and an optional
  `__manifest__.py` version lock. Violations send the task back to dev.
- **Access is enforced by the launcher, not by asking nicely:** read-only and test-only workers run inside
  macOS `sandbox-exec`; only orch commits; a commit made outside orch blocks the task.
- **Questions** from workers land in a *Waiting for you* column; Hermes can answer them, and can resume a
  blocked task with a note (limit configurable in Settings).
- **Notifications** on review, done, blocked, question and resume — macOS banners and/or Telegram via Hermes.

## The Engineering screen

Board (Draft · Running · Waiting for you · Review · Blocked · Done) · Team (roles, drafts, approve) ·
Pipelines · Rules · Settings — with a project picker in the top bar. Everything is doable in the UI;
the `orch` CLI is there for Hermes and for scripting.

## Install

```sh
./scripts/install.sh            # from this folder (or ../install.sh engineering)
```

Then add `orch` under `plugins.enabled` in `~/.hermes/config.yaml` and restart Hermes Desktop.
Open **Engineering** in the sidebar, pick a project, press **Create board**, add roles in **Team**, a
pipeline in **Pipelines**, then **New task**.

## Develop

```sh
uv run pytest -q                                   # Python (CLI, runner, service, backend routes)
(cd desktop-plugin/orch && node --test test/)      # UI logic
(cd desktop-plugin/orch && ./build.sh)             # rebuild plugin.js (needs esbuild via npx)
```

Layout: `orch/` core + CLI · `hermes-plugin/orch/` backend routes for the app ·
`desktop-plugin/orch/` the Engineering screen · `skill/orch/SKILL.md` teaches Hermes the workflow.

## Limits

- macOS only (sandboxing uses `sandbox-exec`).
- Built against Hermes v0.21 plugin interfaces; a Hermes update can require changes here.
- Workers use their own CLI logins (Codex, Devin) or a provider key passed by name (`env_keys`); orch never
  stores secret values.
