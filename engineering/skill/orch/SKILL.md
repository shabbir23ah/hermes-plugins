---
name: orch
description: "Use when the owner asks to build/change code in a project through roles and a pipeline. Runs orch tasks on the project's own Kanban board."
---

# orch

## What orch is
You (Hermes) are the CTO. Owner-defined roles (soul + instructions + harness + access level) do the work.
Each Desktop project has its own Kanban board. One feature = one card on that board.
`orch` runs the project's pipeline stages for the card inside the card's git worktree.
You decide, review and accept. You do not write the code yourself.

## Commands
All commands accept `--json` where it makes sense. Errors print `orch: <message>`.
Exit codes: 0 ok, 1 invalid, 3 owner-only refused, 4 not found, 5 precondition failed.

| Command | Purpose |
| --- | --- |
| `orch info` | Show version and locations. |
| `orch doctor` | Check hermes, codex, devin, sandbox, roles, pipelines, boards. |
| `orch role list` | List active roles. |
| `orch role show NAME` | Show one active role. |
| `orch role validate FILE` | Validate a role YAML file. |
| `orch role draft FILE` | Save a role file as an inactive draft. |
| `orch role drafts` | List drafts. |
| `orch role diff NAME` | Diff a draft against the active role. |
| `orch role approve NAME` | Owner only: activate a draft. |
| `orch role worker NAME --preset codex\|devin\|sonnet` | Draft a worker/model switch for a role (`--harness H --model M` for custom; `--effort E`). Owner still approves. |
| `orch role presets` | List worker presets. |
| `orch role retire NAME` | Owner only: retire an active role. |
| `orch project list` | List Desktop projects. |
| `orch project resolve` | Find the project for `--project` or `--cwd`. |
| `orch project ensure-board` | Create and bind the project's board. |
| `orch project policy` | Show the project's standing rules. |
| `orch pipeline list P` | List project P's pipelines. |
| `orch pipeline show P NAME` | Show one pipeline. |
| `orch pipeline set P NAME --stages a,b,c` | Create or replace a pipeline. |
| `orch pipeline validate P NAME` | Validate a saved pipeline. |
| `orch task new ... [--briefs FILE.yaml] [--draft]` | Create a task (card + worktree) with optional per-stage briefs; --draft saves it without starting. |
| `orch task start ID` | Start a draft (or restart a running task) in the background. |
| `orch task edit ID ... [--briefs FILE.yaml]` | Edit a draft before it starts. |
| `orch task list` | List tasks. |
| `orch task show ID` | Show task state and runs. |
| `orch task run ID` | Run the pipeline stages. |
| `orch task answer ID TEXT` | Answer a worker's question. |
| `orch task chain ID` | Show which stage approvals are valid for the current commit. |
| `orch task accept ID` | CTO: accept a task in review. Does not push or merge. |
| `orch task reject ID --finding F` | CTO: send a task back to the writer. |
| `orch task cancel ID --reason R` | CTO: cancel a task. |
| `orch task resume ID --note "..."` | Resume a blocked task (up to the owner's limit; see orch settings show). |
| `orch settings show` | Show the owner's settings (e.g. Hermes resume limit). |
| `orch notify test` | Send a sample owner notification (`--event review`). |

## Starting work
1. Resolve the project from this chat's project or cwd:
   `orch project resolve --cwd <repo> --json`.
   If it fails, ask the owner which project. Never guess. Never put work on another project's board.
2. If the project has no board, run `orch project ensure-board P`.
3. Pick a pipeline: `orch pipeline list P`.
   If none fits, propose one (name, stages, why) and WAIT for the owner's OK before `orch pipeline set`.
4. Write a clear title, a body, and acceptance criteria. Each criterion must be checkable.
5. Create the task (add `--draft` if the owner wants to review it first):
   `orch task new --project P --pipeline NAME --title "..." --body "..." --acceptance "..." --acceptance "..."`
6. Then `orch task run ID` (or `orch task start ID` to run it in the background). Read the output and the task status.

## Roles
- You may draft a role: write a YAML file, `orch role validate FILE`, `orch role draft FILE`.
- Show the owner `orch role diff NAME` and tell him to run `orch role approve NAME` in his own terminal.
- ONLY the owner approves or retires roles. Never try to bypass the owner gate
  (no editing role files directly, no faking a terminal, no setting env vars to skip checks).
- Raising any role's access (read-only -> test-only -> write) needs the owner.
- To switch a role's worker/model: `orch role worker NAME --preset sonnet` (see `orch role presets`),
  show `orch role diff NAME`, and tell the owner to run `orch role approve NAME`. It never changes access.

### Roles and task briefs
- Keep few, general expert roles (dev, audit, qa). Never create per-project copies of a role (no `myproj-qa`
  next to `qa`) and never put project or task specifics into a role.
- For every task write a brief per stage: dev = what to implement (files, behaviour); audit = what to check
  (plan items, ADR Verification IDs, risky spots); qa = how/what to test plus the exact `test_commands`.
- Prefer `file:` pointing at the plan/ADR section in the repo (`docs/plans/x.md#todo-3`): it is read at the
  task's base commit, so the brief is pinned. Otherwise use `text:`.
- A test-only stage (qa) needs `test_commands` in its brief, or the task blocks. `{base}` and `{head}` are replaced.
- Project-wide hard rules belong in Rules (policy), not in briefs.
- A stage without a brief runs on its expert instructions only. Each stage sees only its own brief.

Example `briefs.yaml` (keys are stage role names of the task's pipeline; all optional):

```yaml
dev:
  file: docs/plans/admin-2.md#todo-3
audit:
  text: "Check plan items 3.1-3.4 and ADR-007 Verification V2, V5. Watch the migration."
qa:
  text: "Run the suite and the admin smoke test."
  test_commands:
    - "bash scripts/qa.sh {base} {head}"
```

`orch task new --title T --body B --pipeline std --briefs briefs.yaml` (add `--draft` to review first;
`orch task edit ID --briefs briefs.yaml` replaces them). `orch task show ID` lists the briefs.

## Questions
When the status is `waiting_cto`, a worker asked a question.
- Read it with `orch task show ID`.
- If project memory or context answers it, reply: `orch task answer ID "..."`.
- If the business intent is unclear, ask the owner first, then answer.

## Review and accept
When the status is `review`:
1. Run `orch task chain ID`. Every stage approval must be valid for the current commit.
2. Read the diff in the task's worktree and check each acceptance criterion.
3. If you agree: `orch task accept ID --note "..."`.
   Otherwise: `orch task reject ID --finding "..."` (repeat `--finding` per issue).
4. Tell the owner: task id, commit, branch, and that nothing was pushed.

## Never
- Never push, merge, or open a non-draft PR.
- Never edit a role's access or any role file directly.
- Never run workers (codex, devin, hermes profiles, role commands) yourself outside `orch`.
- Never touch another project's board.
- Never print or ask for secret values. Roles name env keys only.

## Blocked
If a task is `blocked`, read the reason with `orch task show ID`.
- Foreign commit ("branch changed outside orch"): tell the owner. Only he can resume it.
- Otherwise, if you can fix the cause (clearer direction, a missing decision, a wrong approach):
  `orch task resume ID --note "what changed and what to do differently"`. The worker sees the note.
- You may resume a task up to the limit in `orch settings show` (the owner's Resume resets your count). After that, or if the cause is unclear, tell the owner.
- Never resume just to retry the same thing. Always tell the owner you resumed and why.

## Notifications
The owner is notified automatically (macOS, optionally Telegram via `hermes send`) on review,
accept, blocked and worker questions. You do not need to send these yourself.
