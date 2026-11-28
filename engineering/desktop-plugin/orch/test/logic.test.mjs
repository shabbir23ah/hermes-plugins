import assert from 'node:assert/strict'
import test from 'node:test'

import {
  activeProject, formToLimit, limitToForm, NOTIFY_EVENTS, listProjects, pickProject, buildRolePayload, emptyRoleForm, formatDuration, formToPolicy, groupTasks, isRoleProfile, laneOf, LANES,
  outcomeTone, parseApiError, pipelineStagesValid, policyProblems, policyToForm, roleToForm, snapshotStatuses,
  statusLabel, stageDots, statusTransitions, validateRoleForm, briefsFormToPayload, briefsToForm
} from '../src/logic.js'

const proj = (o = {}) => ({ id: 'p1', slug: 'demo', name: 'Demo', board_slug: 'demo-board', primary_path: '/x', archived: false, ...o })
const payload = (o = {}, active = 'p1') => ({ projects: [proj(o)], active_id: active })

test('activeProject', () => {
  assert.deepEqual(activeProject(payload()), { id: 'p1', slug: 'demo', name: 'Demo', board: 'demo-board' })
  assert.equal(activeProject(payload({ board_slug: '' })).board, null)
  assert.equal(activeProject(payload({ archived: true })), null)
  assert.equal(activeProject(payload({}, 'nope')), null)
  assert.equal(activeProject({ projects: [] }), null)
  assert.equal(activeProject(null), null)
  assert.equal(activeProject(undefined), null)
})

test('isRoleProfile', () => {
  assert.equal(isRoleProfile('orch-dev'), true)
  assert.equal(isRoleProfile('default'), false)
  assert.equal(isRoleProfile('my-orch-dev'), false)
  assert.equal(isRoleProfile(null), false)
  assert.equal(isRoleProfile(undefined), false)
})

test('laneOf: known and unknown statuses', () => {
  for (const l of LANES) assert.equal(laneOf(l.id), l.id)
  assert.equal(laneOf('waiting_cto'), 'waiting_cto')
  assert.equal(laneOf('weird'), 'blocked')
  assert.equal(laneOf(undefined), 'blocked')
  assert.equal(laneOf({ status: 'weird' }), 'blocked')
  assert.deepEqual(LANES.map(l => l.id), ['draft', 'running', 'waiting_cto', 'review', 'blocked', 'done'])
  assert.deepEqual(LANES.map(l => l.label), ['Draft', 'Running', 'Waiting for you', 'Review', 'Blocked', 'Done'])
})

test('laneOf: drafts, never-started running, cancelled', () => {
  assert.equal(laneOf({ status: 'draft' }), 'draft')
  assert.equal(laneOf({ status: 'draft', run_count: 3, active: true }), 'draft')
  assert.equal(laneOf({ status: 'running', run_count: 0, active: false }), 'draft')
  assert.equal(laneOf({ status: 'running', run_count: 0 }), 'draft')
  assert.equal(laneOf({ status: 'running', run_count: 2, active: false }), 'running')
  assert.equal(laneOf({ status: 'running', run_count: 0, active: true }), 'running')
  assert.equal(laneOf({ status: 'running' }), 'running') // old payload without run_count
  assert.equal(laneOf({ status: 'cancelled' }), null)
  assert.equal(laneOf('cancelled'), null)
  assert.equal(laneOf('draft'), 'draft')
})

test('statusLabel: draft and cancelled', () => {
  assert.equal(statusLabel('draft'), 'Draft')
  assert.equal(statusLabel('cancelled'), 'Cancelled')
  assert.equal(statusLabel('waiting_cto'), 'Waiting for you')
  assert.equal(statusLabel('weird'), 'weird')
})

test('groupTasks: every lane, updated desc, ties by id, cancelled kept apart', () => {
  const g = groupTasks([
    { task_id: 'b', status: 'running', run_count: 1, updated_at: 10 },
    { task_id: 'a', status: 'running', run_count: 1, updated_at: 10 },
    { task_id: 'c', status: 'running', run_count: 1, updated_at: 20 },
    { task_id: 'd', status: 'running', run_count: 1 },
    { task_id: 'e', status: 'waiting_cto', updated_at: 1 },
    { task_id: 'f', status: 'cancelled', updated_at: 1 },
    { task_id: 'g', status: 'cancelled', updated_at: 5 },
    { task_id: 'h', status: 'draft', updated_at: 1 },
    { task_id: 'i', status: 'running', run_count: 0, active: false, updated_at: 2 },
    null
  ])
  assert.deepEqual(Object.keys(g), [...LANES.map(l => l.id), 'cancelled'])
  assert.deepEqual(g.running.map(t => t.task_id), ['c', 'a', 'b', 'd'])
  assert.deepEqual(g.draft.map(t => t.task_id), ['i', 'h'])
  assert.equal(g.waiting_cto.length, 1)
  assert.deepEqual(g.cancelled.map(t => t.task_id), ['g', 'f'])
  assert.equal('cancelled' in g && LANES.some(l => l.id === 'cancelled'), false)
  assert.deepEqual(groupTasks(undefined).review, [])
  assert.deepEqual(groupTasks(undefined).cancelled, [])
})

test('stageDots: running, waiting, blocked, review, done, cancelled', () => {
  const base = { stages: ['dev', 'rev', 'qa'] }
  assert.deepEqual(stageDots({ ...base, status: 'running', stage_index: 0 }, []), ['current', 'pending', 'pending'])
  assert.deepEqual(stageDots({ ...base, status: 'running', stage_index: 1 }, [{ stage_index: 0, outcome: 'pass' }]), ['pass', 'current', 'pending'])
  assert.deepEqual(stageDots({ ...base, status: 'waiting_cto', stage_index: 1 }, []), ['pass', 'current', 'pending'])
  assert.deepEqual(stageDots({ ...base, status: 'blocked', stage_index: 1 }, []), ['pass', 'fail', 'pending'])
  assert.deepEqual(stageDots({ ...base, status: 'review', stage_index: 2 }, []), ['pass', 'pass', 'pass'])
  assert.deepEqual(stageDots({ ...base, status: 'done', stage_index: 2 }, []), ['pass', 'pass', 'pass'])
  assert.deepEqual(stageDots({ ...base, status: 'cancelled', stage_index: 1 }, []), ['pass', 'pending', 'pending'])
  assert.deepEqual(stageDots({ ...base, status: 'running', stage_index: 2 }, [{ stage_index: 1, outcome: 'changes' }]), ['pass', 'fail', 'current'])
  assert.deepEqual(stageDots({ status: 'running' }, []), [])
  assert.deepEqual(stageDots(null, null), [])
})

test('statusTransitions: first call baselines only', () => {
  const tasks = [{ task_id: 'a', status: 'review' }]
  assert.deepEqual(statusTransitions(null, tasks), [])
  assert.deepEqual(statusTransitions(undefined, tasks), [])
})

test('statusTransitions: only the four notify statuses, only on change', () => {
  const prev = snapshotStatuses([
    { task_id: 'a', status: 'running' }, { task_id: 'b', status: 'review' },
    { task_id: 'c', status: 'running' }, { task_id: 'd', status: 'running' }, { task_id: 'e', status: 'running' }
  ])
  const now = [
    { task_id: 'a', status: 'review' }, // notify
    { task_id: 'b', status: 'review' }, // unchanged
    { task_id: 'c', status: 'cancelled' }, // not a notify status
    { task_id: 'd', status: 'waiting_cto' }, // notify
    { task_id: 'e', status: 'blocked' }, // notify
    { task_id: 'f', status: 'done' } // new task already done: from null
  ]
  const t = statusTransitions(prev, now)
  assert.deepEqual(t.map(x => [x.task.task_id, x.from, x.to]), [
    ['a', 'running', 'review'], ['d', 'running', 'waiting_cto'], ['e', 'running', 'blocked'], ['f', null, 'done']
  ])
  assert.deepEqual(statusTransitions({ a: 'running' }, [{ task_id: 'a', status: 'done' }]).map(x => x.to), ['done'])
  assert.deepEqual(statusTransitions(new Map(), []), [])
})

const goodRole = () => ({
  ...emptyRoleForm(), name: 'dev', description: 'Writes code', harness: 'codex', model: 'gpt-6-luna',
  access: 'write', soul: 's', instructions: 'i'
})

test('validateRoleForm: good form has no problems', () => {
  assert.deepEqual(validateRoleForm(goodRole()), [])
})

test('validateRoleForm: required fields and name regex', () => {
  const p = validateRoleForm(emptyRoleForm())
  for (const k of ['name', 'description', 'model', 'soul', 'instructions']) assert.ok(p.some(x => x.startsWith(k)), k)
  assert.ok(validateRoleForm({ ...goodRole(), name: 'Bad Name' }).some(x => x.startsWith('name')))
  assert.ok(validateRoleForm({ ...goodRole(), name: 'a' }).some(x => x.startsWith('name')))
  assert.deepEqual(validateRoleForm({ ...goodRole(), name: 'rev-2' }), [])
  assert.ok(validateRoleForm({ ...goodRole(), description: 'a\nb' }).some(x => x.startsWith('description')))
  assert.ok(validateRoleForm(null).length > 0)
})

test('validateRoleForm: test commands only when test-only', () => {
  const ro = { ...goodRole(), access: 'read-only' }
  assert.deepEqual(validateRoleForm({ ...ro, test_commands: [] }), [])
  assert.ok(validateRoleForm({ ...ro, test_commands: ['pytest'] }).some(x => x.includes('only allowed')))
  assert.ok(validateRoleForm({ ...ro, access: 'test-only', test_commands: [' '] }).some(x => x.includes('required')))
  assert.deepEqual(validateRoleForm({ ...ro, access: 'test-only', test_commands: ['pytest -q'] }), [])
})

test('validateRoleForm: provider, env keys, numbers, command harness', () => {
  assert.ok(validateRoleForm({ ...goodRole(), provider: 'anthropic' }).some(x => x.startsWith('provider')))
  assert.deepEqual(validateRoleForm({ ...goodRole(), harness: 'hermes', provider: 'anthropic' }), [])
  assert.ok(validateRoleForm({ ...goodRole(), env_keys: ['lower'] }).some(x => x.startsWith('env key')))
  assert.deepEqual(validateRoleForm({ ...goodRole(), env_keys: ['ANTHROPIC_TOKEN'] }), [])
  assert.ok(validateRoleForm({ ...goodRole(), max_attempts: '11' }).some(x => x.startsWith('max attempts')))
  assert.ok(validateRoleForm({ ...goodRole(), max_attempts: 'x' }).some(x => x.startsWith('max attempts')))
  assert.deepEqual(validateRoleForm({ ...goodRole(), max_attempts: '3', timeout_s: '600' }), [])
  assert.ok(validateRoleForm({ ...goodRole(), timeout_s: '5' }).some(x => x.startsWith('timeout')))
  assert.ok(validateRoleForm({ ...goodRole(), harness: 'command', model: '' }).some(x => x.startsWith('command')))
})

test('buildRolePayload: omits empty optionals, converts numbers, keeps only valid combos', () => {
  const p = buildRolePayload({ ...goodRole(), name: ' dev ', max_attempts: '3', env_keys: ['A_B', ' '], provider: 'x' })
  assert.deepEqual(p, {
    name: 'dev', description: 'Writes code', harness: 'codex', access: 'write', soul: 's', instructions: 'i',
    model: 'gpt-6-luna', env_keys: ['A_B'], max_attempts: 3
  })
  const t = buildRolePayload({ ...goodRole(), access: 'read-only', test_commands: ['pytest'], effort: 'high' })
  assert.equal('test_commands' in t, false)
  assert.equal(t.effort, 'high')
  const c = buildRolePayload({ ...goodRole(), access: 'test-only', test_commands: ['pytest'] })
  assert.deepEqual(c.test_commands, ['pytest'])
})

test('roleToForm round-trips through buildRolePayload', () => {
  const role = {
    name: 'rev', version: 2, description: 'Reviews', harness: 'hermes', model: 'm', provider: 'anthropic', effort: 'high',
    access: 'test-only', soul: 's', instructions: 'i', skills: [], env_keys: ['K'], test_commands: ['pytest'],
    max_attempts: 4, timeout_s: 900
  }
  const form = roleToForm(role)
  assert.equal(form.max_attempts, '4')
  const out = buildRolePayload(form)
  assert.deepEqual(out, {
    name: 'rev', description: 'Reviews', harness: 'hermes', access: 'test-only', soul: 's', instructions: 'i',
    model: 'm', provider: 'anthropic', effort: 'high', env_keys: ['K'], test_commands: ['pytest'],
    max_attempts: 4, timeout_s: 900
  })
  assert.deepEqual(roleToForm(null).test_commands, [])
})

const roles = [
  { name: 'dev', access: 'write' }, { name: 'dev2', access: 'write' },
  { name: 'rev', access: 'read-only' }, { name: 'qa', access: 'test-only' }
]

test('pipelineStagesValid', () => {
  assert.deepEqual(pipelineStagesValid(['dev', 'rev', 'qa'], roles), [])
  assert.deepEqual(pipelineStagesValid(['dev'], roles), [])
  assert.ok(pipelineStagesValid([], roles)[0].includes('at least one'))
  assert.ok(pipelineStagesValid(['rev', 'qa'], roles).some(x => x.includes('must be a write role')))
  assert.ok(pipelineStagesValid(['dev', 'dev2'], roles).some(x => x.includes('must not be a write role')))
  assert.ok(pipelineStagesValid(['dev', 'rev', 'rev'], roles).some(x => x.includes('used twice')))
  assert.ok(pipelineStagesValid(['dev', 'ghost'], roles).some(x => x.includes('unknown role')))
  assert.ok(pipelineStagesValid(['dev', ''], roles).some(x => x.includes('choose a role')))
  assert.ok(pipelineStagesValid(['dev'], null).some(x => x.includes('unknown role')))
})

test('parseApiError', () => {
  const e = parseApiError(new Error('400: {"error":"invalid role: a; b","code":1,"problems":["a","b"]}'))
  assert.equal(e.status, 400)
  assert.equal(e.message, 'invalid role: a; b')
  assert.deepEqual(e.problems, ['a', 'b'])
  assert.equal(e.notInstalled, false)

  const n = parseApiError(new Error('503: {"error":"orch not installed: ImportError: x"}'))
  assert.equal(n.notInstalled, true)
  assert.equal(n.message, 'orch not installed: ImportError: x')

  assert.equal(parseApiError(new Error('boom')).message, 'boom')
  assert.equal(parseApiError('plain').status, null)
  assert.equal(parseApiError(new Error('404: {"detail":"Not Found"}')).message, 'Not Found')
  assert.equal(parseApiError(undefined).message, '')
})

test('policy form round trip', () => {
  const f = policyToForm({ forbid_paths: ['a/*'], forbid_manifest_version_change: true, protected_branches: ['main'], max_changed_files: null })
  assert.equal(f.max_changed_files, '')
  assert.deepEqual(formToPolicy(f), { forbid_paths: ['a/*'], forbid_manifest_version_change: true, protected_branches: ['main'] })
  assert.deepEqual(formToPolicy({ ...f, max_changed_files: '12', forbid_paths: ['x', ' '] }).max_changed_files, 12)
  assert.deepEqual(policyProblems(f), [])
  assert.deepEqual(policyProblems({ ...f, max_changed_files: '5' }), [])
  assert.equal(policyProblems({ ...f, max_changed_files: '0' }).length, 1)
  assert.equal(policyProblems({ ...f, max_changed_files: 'x' }).length, 1)
  assert.deepEqual(policyToForm(null).protected_branches, [])
})

test('small formatters', () => {
  assert.equal(formatDuration(42), '42s')
  assert.equal(formatDuration(185), '3m 05s')
  assert.equal(formatDuration(3720), '1h 02m')
  assert.equal(formatDuration(null), '')
  assert.equal(outcomeTone('pass'), 'success')
  assert.equal(outcomeTone('question'), 'warn')
  assert.equal(outcomeTone('changes'), 'destructive')
  assert.equal(outcomeTone(null), 'muted')
})

test('listProjects and pickProject', () => {
  const data = {
    active_id: 'a',
    projects: [
      { id: 'a', slug: 'shop', name: 'Shop', board_slug: 'shop' },
      { id: 'b', slug: 'api', name: 'API', board_slug: 'api' },
      { id: 'c', slug: 'old', name: 'Old', board_slug: 'old', archived: true },
      { id: 'd', slug: 'docs', name: 'Docs', board_slug: null }
    ]
  }
  assert.deepEqual(listProjects(data).map(p => p.id), ['a', 'b', 'd'])
  assert.equal(listProjects(data)[2].board, null)
  assert.deepEqual(listProjects(null), [])
  // picked project wins over the app's active one
  assert.equal(pickProject(data, 'b').slug, 'api')
  // no pick, a stale pick, or an archived pick falls back to the active project
  assert.equal(pickProject(data, null).slug, 'shop')
  assert.equal(pickProject(data, 'gone').slug, 'shop')
  assert.equal(pickProject(data, 'c').slug, 'shop')
  // nothing active and nothing picked
  assert.equal(pickProject({ ...data, active_id: null }, null), null)
})

test('limitToForm / formToLimit', () => {
  assert.deepEqual(limitToForm(null), { mode: 'unlimited', n: '2' })
  assert.deepEqual(limitToForm(undefined), { mode: 'unlimited', n: '2' })
  assert.deepEqual(limitToForm(0), { mode: 'limit', n: '0' })
  assert.deepEqual(limitToForm(5), { mode: 'limit', n: '5' })
  assert.deepEqual(formToLimit({ mode: 'unlimited', n: 'junk' }), { ok: true, value: null })
  assert.deepEqual(formToLimit({ mode: 'limit', n: ' 7 ' }), { ok: true, value: 7 })
  assert.deepEqual(formToLimit({ mode: 'limit', n: '0' }), { ok: true, value: 0 })
  assert.deepEqual(formToLimit({ mode: 'limit', n: '100' }), { ok: true, value: 100 })
  for (const n of ['', '101', '-1', '2.5', 'abc', '1e2']) {
    assert.deepEqual(formToLimit({ mode: 'limit', n }), { ok: false, error: 'Enter a whole number from 0 to 100' })
  }
})

test('NOTIFY_EVENTS includes resumed', () => {
  assert.ok(NOTIFY_EVENTS.includes('resumed'))
})

test('briefsToForm / briefsFormToPayload', () => {
  const stages = ['dev', 'qa']
  const empty = { mode: 'text', text: '', file: '', test_commands: [] }
  assert.deepEqual(briefsToForm(stages, null), { dev: empty, qa: empty })
  const stored = {
    dev: { source: 'file', file: 'docs/p.md', anchor: 'todo-3', text: 'resolved', test_commands: [] },
    qa: { source: 'text', file: null, anchor: null, text: 'run it', test_commands: ['bash qa.sh {base} {head}'] },
    gone: { source: 'text', text: 'x', test_commands: [] }
  }
  const form = briefsToForm(stages, stored)
  assert.deepEqual(form.dev, { mode: 'file', text: '', file: 'docs/p.md#todo-3', test_commands: [] })
  assert.deepEqual(form.qa, { mode: 'text', text: 'run it', file: '', test_commands: ['bash qa.sh {base} {head}'] })
  assert.equal(form.gone, undefined)
  assert.deepEqual(briefsFormToPayload(stages, form), {
    dev: { file: 'docs/p.md#todo-3' },
    qa: { text: 'run it', test_commands: ['bash qa.sh {base} {head}'] }
  })
})

test('briefsFormToPayload drops empty cards, trims, ignores other stages and the unused mode', () => {
  const form = {
    dev: { mode: 'text', text: '  do x \n', file: 'ignored.md', test_commands: [] },
    audit: { mode: 'text', text: '   ', file: '', test_commands: [] },
    qa: { mode: 'file', text: 'ignored', file: ' docs/q.md ', test_commands: [' pytest -q ', ' '] },
    old: { mode: 'text', text: 'not in pipeline', file: '', test_commands: [] }
  }
  assert.deepEqual(briefsFormToPayload(['dev', 'audit', 'qa'], form), {
    dev: { text: 'do x' },
    qa: { file: 'docs/q.md', test_commands: ['pytest -q'] }
  })
  assert.deepEqual(briefsFormToPayload(['dev'], { dev: { mode: 'file', file: '', text: 'x', test_commands: [] } }), {})
  assert.deepEqual(briefsFormToPayload(['qa'], { qa: { mode: 'text', text: '', file: '', test_commands: ['t'] } }), {
    qa: { test_commands: ['t'] }
  })
  assert.deepEqual(briefsFormToPayload(['dev'], null), {})
})
