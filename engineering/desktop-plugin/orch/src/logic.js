// Pure helpers for the orch "Engineering" plugin. No imports: unit-tested with `node --test`.

export const LANES = [
  { id: 'draft', label: 'Draft' },
  { id: 'running', label: 'Running' },
  { id: 'waiting_cto', label: 'Waiting for you' },
  { id: 'review', label: 'Review' },
  { id: 'blocked', label: 'Blocked' },
  { id: 'done', label: 'Done' }
]

export const NOTIFY_STATUSES = ['review', 'blocked', 'waiting_cto', 'done']
export const HARNESSES = ['codex', 'devin', 'hermes', 'command']
export const EFFORTS = ['low', 'medium', 'high', 'xhigh']
export const ACCESS_LEVELS = ['read-only', 'test-only', 'write']
export const NOTIFY_EVENTS = ['review', 'done', 'blocked', 'question', 'resumed']

/** settings.cto_resume_limit (int | null) -> form state. */
export function limitToForm(v) {
  if (v === null || v === undefined) return { mode: 'unlimited', n: '2' }
  return { mode: 'limit', n: String(v) }
}

/** Form state -> { ok:true, value:int|null } or { ok:false, error }. */
export function formToLimit(form) {
  if (form && form.mode === 'unlimited') return { ok: true, value: null }
  const s = String((form && form.n) ?? '').trim()
  if (!/^\d+$/.test(s) || Number(s) > 100) return { ok: false, error: 'Enter a whole number from 0 to 100' }
  return { ok: true, value: Number(s) }
}

export const ROLE_NAME_RE = /^[a-z0-9][a-z0-9-]{1,40}$/
export const ENV_KEY_RE = /^[A-Z][A-Z0-9_]*$/
const NEEDS_MODEL = ['codex', 'devin', 'hermes']

const ROLE_PROFILE_TITLE = 'This is an orch role profile'
const ROLE_PROFILE_MESSAGE = 'Switch to your main profile to use Engineering.'

export { ROLE_PROFILE_MESSAGE, ROLE_PROFILE_TITLE }

/** True for orch role profiles (names starting with `orch-`). */
export function isRoleProfile(name) {
  return typeof name === 'string' && name.startsWith('orch-')
}

function shapeProject(p) {
  return { id: p.id, slug: p.slug, name: p.name, board: p.board_slug || null }
}

/** projects.list payload -> every non-archived project, shaped for the UI. */
export function listProjects(payload) {
  if (!payload || typeof payload !== 'object') return []
  const projects = Array.isArray(payload.projects) ? payload.projects : []
  return projects.filter(p => p && p.id && !p.archived).map(shapeProject)
}

/** projects.list payload -> the active project, or null (none, unknown id, archived). */
export function activeProject(payload) {
  const id = payload && typeof payload === 'object' ? payload.active_id : null
  return listProjects(payload).find(p => p.id === id) || null
}

/** The project the Engineering page shows: the one picked there, else the app's active one. */
export function pickProject(payload, chosenId) {
  const all = listProjects(payload)
  return (chosenId && all.find(p => p.id === chosenId)) || activeProject(payload)
}

/**
 * Task (or bare status string) -> lane id, or null for cancelled tasks (not shown in lanes).
 * A `running` task that never ran and has no active background run is really a draft.
 * Unknown statuses land in 'blocked' so they are never hidden.
 */
export function laneOf(task) {
  const status = task !== null && typeof task === 'object' ? task.status : task
  if (status === 'cancelled') return null
  if (status === 'running' && task !== null && typeof task === 'object') {
    if (task.run_count === 0 && task.active !== true) return 'draft'
    return 'running'
  }
  return LANES.some(l => l.id === status) ? status : 'blocked'
}

export function statusLabel(status) {
  if (status === 'cancelled') return 'Cancelled'
  const lane = LANES.find(l => l.id === status)
  return lane ? lane.label : String(status || 'unknown')
}

const byRecent = (a, b) => {
  const d = (b.updated_at || 0) - (a.updated_at || 0)
  return d !== 0 ? d : String(a.task_id).localeCompare(String(b.task_id))
}

/** tasks -> {laneId: tasks[], cancelled: tasks[]}; each list sorted by updated_at desc, then task_id. */
export function groupTasks(tasks) {
  const out = {}
  for (const l of LANES) out[l.id] = []
  out.cancelled = []
  for (const t of Array.isArray(tasks) ? tasks : []) {
    if (!t) continue
    const lane = laneOf(t)
    if (lane === null) out.cancelled.push(t)
    else out[lane].push(t)
  }
  for (const k of Object.keys(out)) out[k].sort(byRecent)
  return out
}

const FAILISH = new Set(['changes', 'invalid', 'timeout', 'access_violation', 'policy_violation', 'error', 'blocked'])

function latestRun(runs, stage) {
  const list = Array.isArray(runs) ? runs : []
  for (let n = list.length - 1; n >= 0; n--) {
    if (list[n] && list[n].stage_index === stage) return list[n]
  }
  return null
}

/** One dot per stage: 'pass' | 'current' | 'pending' | 'fail'. */
export function stageDots(task, runs) {
  const stages = Array.isArray(task?.stages) ? task.stages : []
  const idx = Number.isInteger(task?.stage_index) ? task.stage_index : 0
  const status = task?.status
  if (status === 'review' || status === 'done') return stages.map(() => 'pass')
  return stages.map((_, i) => {
    if (i < idx) {
      const last = latestRun(runs, i)
      return last && FAILISH.has(last.outcome) ? 'fail' : 'pass'
    }
    if (i === idx) {
      if (status === 'running' || status === 'waiting_cto') return 'current'
      if (status === 'blocked') return 'fail'
    }
    return 'pending'
  })
}

function statusEntries(prev) {
  if (prev instanceof Map) return prev
  return new Map(Object.entries(prev || {}))
}

/** {task_id: status} snapshot of a task list (what the caller keeps between polls). */
export function snapshotStatuses(tasks) {
  const m = new Map()
  for (const t of Array.isArray(tasks) ? tasks : []) if (t && t.task_id) m.set(t.task_id, t.status)
  return m
}

/**
 * Status changes worth a native notification. `prevMap` is null/undefined on the first poll
 * (which only baselines -> empty list). Tasks not seen before count as `from: null`.
 */
export function statusTransitions(prevMap, tasks) {
  if (prevMap === null || prevMap === undefined) return []
  const prev = statusEntries(prevMap)
  const out = []
  for (const t of Array.isArray(tasks) ? tasks : []) {
    if (!t || !t.task_id) continue
    const from = prev.has(t.task_id) ? prev.get(t.task_id) : null
    if (from !== t.status && NOTIFY_STATUSES.includes(t.status)) out.push({ task: t, from, to: t.status })
  }
  return out
}

const NOTIFY_TITLES = {
  review: 'Ready for your review',
  blocked: 'Task blocked',
  waiting_cto: 'Waiting for your answer',
  done: 'Task done'
}

export function notifyText(transition, projectName) {
  const task = transition.task
  const title = NOTIFY_TITLES[transition.to] || 'Task updated'
  const body = task.title || task.task_id
  return { title: projectName ? `${title} — ${projectName}` : title, body }
}

/** Run outcome -> Badge variant. */
export function outcomeTone(outcome) {
  if (outcome === 'pass') return 'success'
  if (outcome === 'question') return 'warn'
  if (outcome === null || outcome === undefined || outcome === 'interrupted') return 'muted'
  return 'destructive'
}

/** Short run duration: "42s", "3m 05s", "1h 02m". */
export function formatDuration(seconds) {
  if (typeof seconds !== 'number' || !Number.isFinite(seconds) || seconds < 0) return ''
  const s = Math.round(seconds)
  if (s < 60) return `${s}s`
  const m = Math.floor(s / 60)
  if (m < 60) return `${m}m ${String(s % 60).padStart(2, '0')}s`
  return `${Math.floor(m / 60)}h ${String(m % 60).padStart(2, '0')}m`
}

export function runDuration(run) {
  if (!run) return ''
  if (typeof run.duration_s === 'number') return formatDuration(run.duration_s)
  if (run.started_at && run.finished_at) return formatDuration(run.finished_at - run.started_at)
  return ''
}

/** "codex · gpt-6-luna" style worker label for a role. */
export function workerLabel(role) {
  if (!role) return ''
  const parts = [role.harness, role.model].filter(Boolean)
  return parts.join(' · ')
}

/** Error from ctx.rest ("409: {json}" or plain text) -> {status, message, problems, notInstalled}. */
export function parseApiError(err) {
  const raw = typeof err === 'string' ? err : err && err.message ? String(err.message) : String(err ?? '')
  const m = /^\s*(\d{3})\b/.exec(raw)
  const status = m ? Number(m[1]) : null
  let message = raw
  let problems = []
  const brace = raw.indexOf('{')
  if (brace !== -1) {
    try {
      const j = JSON.parse(raw.slice(brace))
      if (j && typeof j === 'object') {
        const d = j.error ?? j.detail
        if (typeof d === 'string') message = d
        else if (d !== undefined && d !== null) message = JSON.stringify(d)
        if (Array.isArray(j.problems)) problems = j.problems.map(String)
      }
    } catch {
      // not JSON: keep the raw text
    }
  }
  const notInstalled = status === 503 || /orch not installed/.test(message)
  return { status, message, problems, notInstalled }
}

// ---- role form ------------------------------------------------------------

export function emptyRoleForm() {
  return {
    name: '', description: '', harness: 'codex', model: '', provider: '', effort: '',
    access: 'read-only', soul: '', instructions: '', skills: [], env_keys: [], test_commands: [],
    command: [], max_attempts: '', timeout_s: ''
  }
}

const strList = v => (Array.isArray(v) ? v.map(String) : [])

/** Role dict from the API -> editable form state. */
export function roleToForm(role) {
  const r = role || {}
  return {
    ...emptyRoleForm(),
    name: r.name || '', description: r.description || '', harness: r.harness || 'codex',
    model: r.model || '', provider: r.provider || '', effort: r.effort || '',
    access: r.access || 'read-only', soul: r.soul || '', instructions: r.instructions || '',
    skills: strList(r.skills), env_keys: strList(r.env_keys), test_commands: strList(r.test_commands),
    command: strList(r.command),
    max_attempts: r.max_attempts === undefined || r.max_attempts === null ? '' : String(r.max_attempts),
    timeout_s: r.timeout_s === undefined || r.timeout_s === null ? '' : String(r.timeout_s)
  }
}

const nonBlank = list => strList(list).map(s => s.trim()).filter(Boolean)
const blank = v => typeof v !== 'string' || !v.trim()

function intField(v) {
  if (typeof v === 'number') return v
  const s = String(v ?? '').trim()
  return /^-?\d+$/.test(s) ? Number(s) : NaN
}

/** Client-side problems for the role form (the server still has the last word). */
export function validateRoleForm(form) {
  const f = form || {}
  const problems = []
  if (blank(f.name)) problems.push('name: required')
  else if (!ROLE_NAME_RE.test(f.name.trim())) problems.push('name: use 2-41 lowercase letters, digits or dashes, starting with a letter or digit')
  if (blank(f.description)) problems.push('description: required')
  else if (f.description.length > 200 || /[\r\n]/.test(f.description)) problems.push('description: one line, at most 200 characters')
  if (!HARNESSES.includes(f.harness)) problems.push(`harness: must be one of ${HARNESSES.join(', ')}`)
  if (NEEDS_MODEL.includes(f.harness) && blank(f.model)) problems.push(`model: required for the ${f.harness} harness`)
  if (!blank(f.provider) && f.harness !== 'hermes') problems.push('provider: only for the hermes harness')
  if (f.effort && !EFFORTS.includes(f.effort)) problems.push(`effort: must be one of ${EFFORTS.join(', ')}`)
  if (!ACCESS_LEVELS.includes(f.access)) problems.push(`access: must be one of ${ACCESS_LEVELS.join(', ')}`)
  if (blank(f.soul)) problems.push('soul: required')
  if (blank(f.instructions)) problems.push('instructions: required')
  const tests = nonBlank(f.test_commands)
  if (f.access === 'test-only' && tests.length === 0) problems.push('test commands: at least one is required for test-only access')
  if (f.access !== 'test-only' && tests.length > 0) problems.push('test commands: only allowed for test-only access')
  if (f.harness === 'command' && nonBlank(f.command).length === 0) problems.push('command: required for the command harness')
  for (const k of nonBlank(f.env_keys)) {
    if (!ENV_KEY_RE.test(k)) problems.push(`env key ${k}: use UPPER_SNAKE_CASE`)
  }
  if (!blank(String(f.max_attempts ?? ''))) {
    const n = intField(f.max_attempts)
    if (!(n >= 1 && n <= 10)) problems.push('max attempts: a whole number from 1 to 10')
  }
  if (!blank(String(f.timeout_s ?? ''))) {
    const n = intField(f.timeout_s)
    if (!(n >= 60 && n <= 14400)) problems.push('timeout: a whole number of seconds from 60 to 14400')
  }
  return problems
}

/** Form state -> the `role` dict for POST /roles/drafts. Empty optionals are omitted. */
export function buildRolePayload(form) {
  const f = form || {}
  const out = {
    name: String(f.name || '').trim(),
    description: String(f.description || '').trim(),
    harness: f.harness,
    access: f.access,
    soul: f.soul,
    instructions: f.instructions
  }
  if (!blank(f.model)) out.model = f.model.trim()
  if (!blank(f.provider) && f.harness === 'hermes') out.provider = f.provider.trim()
  if (f.effort) out.effort = f.effort
  const skills = nonBlank(f.skills)
  if (skills.length && f.harness === 'hermes') out.skills = skills
  const env = nonBlank(f.env_keys)
  if (env.length) out.env_keys = env
  const tests = nonBlank(f.test_commands)
  if (f.access === 'test-only' && tests.length) out.test_commands = tests
  const cmd = nonBlank(f.command)
  if (f.harness === 'command' && cmd.length) out.command = cmd
  if (!blank(String(f.max_attempts ?? ''))) out.max_attempts = intField(f.max_attempts)
  if (!blank(String(f.timeout_s ?? ''))) out.timeout_s = intField(f.timeout_s)
  return out
}

// ---- task stage briefs ----------------------------------------------------

export function emptyBriefCard() {
  return { mode: 'text', text: '', file: '', test_commands: [] }
}

/** Stored briefs ({role: {source, file, anchor, text, test_commands}}) -> one editable card per stage. */
export function briefsToForm(stages, stored) {
  const out = {}
  for (const role of strList(stages)) {
    const b = (stored && typeof stored === 'object' && stored[role]) || null
    if (!b) {
      out[role] = emptyBriefCard()
      continue
    }
    const isFile = b.source === 'file' && typeof b.file === 'string' && b.file
    out[role] = {
      mode: isFile ? 'file' : 'text',
      text: !isFile && typeof b.text === 'string' ? b.text : '',
      file: isFile ? b.file + (b.anchor ? `#${b.anchor}` : '') : '',
      test_commands: strList(b.test_commands)
    }
  }
  return out
}

/** Editable cards -> the `briefs` input for the API. Only the chosen stages; empty cards are dropped, text trimmed. */
export function briefsFormToPayload(stages, form) {
  const out = {}
  for (const role of strList(stages)) {
    const c = (form && form[role]) || null
    if (!c) continue
    const item = {}
    if (c.mode === 'file') {
      if (!blank(c.file)) item.file = c.file.trim()
    } else if (!blank(c.text)) {
      item.text = c.text.trim()
    }
    const tests = nonBlank(c.test_commands)
    if (tests.length) item.test_commands = tests
    if (Object.keys(item).length) out[role] = item
  }
  return out
}

// ---- pipelines ------------------------------------------------------------

/** Problems for an ordered stage list given the active roles ([{name, access}]). */
export function pipelineStagesValid(stages, roles) {
  const list = Array.isArray(stages) ? stages : []
  const problems = []
  if (list.length === 0) return ['add at least one stage']
  const byName = new Map((Array.isArray(roles) ? roles : []).filter(r => r && r.name).map(r => [r.name, r]))
  const seen = new Set()
  list.forEach((name, i) => {
    if (!name) {
      problems.push(`stage ${i + 1}: choose a role`)
      return
    }
    if (seen.has(name)) {
      problems.push(`stage ${i + 1}: ${name} is used twice`)
      return
    }
    seen.add(name)
    const role = byName.get(name)
    if (!role) {
      problems.push(`stage ${i + 1}: unknown role ${name}`)
      return
    }
    if (i === 0 && role.access !== 'write') problems.push(`stage 1: ${name} must be a write role (it has ${role.access})`)
    else if (i > 0 && role.access === 'write') problems.push(`stage ${i + 1}: ${name} must not be a write role`)
  })
  return problems
}

// ---- rules ----------------------------------------------------------------

export function policyToForm(p) {
  const x = p || {}
  return {
    forbid_paths: strList(x.forbid_paths),
    forbid_manifest_version_change: x.forbid_manifest_version_change === true,
    protected_branches: strList(x.protected_branches),
    max_changed_files: x.max_changed_files === null || x.max_changed_files === undefined ? '' : String(x.max_changed_files)
  }
}

export function policyProblems(form) {
  const v = String(form?.max_changed_files ?? '').trim()
  if (v === '') return []
  const n = intField(v)
  return n >= 1 ? [] : ['max changed files: a whole number of at least 1, or empty for no limit']
}

export function formToPolicy(form) {
  const out = {
    forbid_paths: nonBlank(form.forbid_paths),
    forbid_manifest_version_change: form.forbid_manifest_version_change === true,
    protected_branches: nonBlank(form.protected_branches)
  }
  const v = String(form.max_changed_files ?? '').trim()
  if (v !== '') out.max_changed_files = intField(v)
  return out
}
