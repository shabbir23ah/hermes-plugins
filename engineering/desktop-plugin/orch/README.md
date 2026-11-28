# Engineering — Hermes Desktop plugin for hermes-orch (id `orch`)

One Desktop page, **Engineering** (route `/orch`, sidebar entry), for everything the owner does with
hermes-orch: no terminal needed. It replaces the old read-only `project-kanban` plugin.

It talks to the backend plugin in `hermes-plugin/orch` (REST under `/api/plugins/orch/*`) through `ctx.rest`,
and finds the active project with the gateway's `projects.list`.

## Install

1. Install the backend plugin (`hermes-plugin/orch`) so `/api/plugins/orch/*` exists.
2. Copy this folder to `~/.hermes/desktop-plugins/orch/` (only `plugin.js` is needed at runtime).
3. In Hermes Desktop enable it under Capabilities > Plugins (off by default), then open **Engineering**.

## Tabs

- **Board** — lanes Running, Waiting for you, Review, Blocked, Done, Cancelled; refreshes every 5 s.
  *New task* (title, description, acceptance criteria, pipeline) creates the task and starts it.
  Click a card for the detail panel: stage dots, runs (summary, findings, evidence, output tail), chain validity,
  and the actions for its status (Answer, Accept / Reject, Resume with typed task id, Cancel).
  A project without a board shows **Create board**.
- **Team** — active roles; open one to see soul, instructions and settings, then *Change worker* (preset or custom),
  *Edit (as draft)* or *Retire*. *New role* opens the full form; every server problem is listed inline.
  Drafts show their diff and need **Approve** (type the role name). The tab shows the number of pending drafts.
  Drafts made by Hermes or by you stay inactive until you approve them. (The backend has no discard, so there is no Discard button.)
- **Stage briefs** — New task / Edit draft show one card per pipeline stage: text or a repo file (`docs/plans/x.md#section`, pinned to the task's base commit), plus test commands for test-only stages. The task panel lists them under *Briefs*.
- **Pipelines** — pipelines of the active project; create or edit with an ordered stage list.
- **Rules** — standing rules: forbidden paths, block manifest version change, protected branches, max changed files.
- **Settings** — macOS / Telegram notifications and events, plus a health panel (backend reachable, counts,
  "orch backend not installed" on a 503).

## Behaviour notes

- On an orch role profile (`orch-*`) the page only says "Switch to your main profile".
- Native alerts (`ctx.os.notify`, shown only while you are away from Hermes) fire when a task changes to review, blocked,
  waiting for you or done. The first poll only records a baseline; nothing navigates or opens by itself.
  While the page is closed a light background poll keeps the alerts working.
- Resume, Approve and Retire ask you to type the task id / role name.

## Develop

    ./build.sh                          # rebuild plugin.js from src/ (needs the Hermes app's esbuild)
    node --test test/logic.test.mjs     # unit tests for src/logic.js
