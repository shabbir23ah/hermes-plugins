// REST client for the orch backend plugin (`/api/plugins/orch/*`) via `ctx.rest`.
// The plugin entry calls `bind(ctx, getProfile)` once; every view imports the functions below.

import { parseApiError } from './logic.js'

let ctx = null
let getProfile = () => ''

export function bind(pluginCtx, profileGetter) {
  ctx = pluginCtx
  getProfile = profileGetter || (() => '')
}

/** Plugin-scoped JSON storage (or a no-op stand-in before register()). */
export function storage() {
  return ctx?.storage ?? { get: (_k, fallback) => fallback, set() {}, remove() {} }
}

export function osNotify(input) {
  try {
    ctx?.os?.notify?.(input)
  } catch {
    // a missing native bridge must never break the page
  }
}

const q = params => {
  const parts = []
  for (const [k, v] of Object.entries(params || {})) {
    if (v !== undefined && v !== null && v !== '') parts.push(`${encodeURIComponent(k)}=${encodeURIComponent(v)}`)
  }
  const profile = getProfile()
  if (profile) parts.push(`profile=${encodeURIComponent(profile)}`)
  return parts.length ? `?${parts.join('&')}` : ''
}

function call(method, path, params, body) {
  if (!ctx) return Promise.reject(new Error('orch plugin is not registered'))
  const opts = { method }
  if (body !== undefined) opts.body = body
  return ctx.rest(`${path}${q(params)}`, opts)
}

const get = (path, params) => call('GET', path, params)
const post = (path, body, params) => call('POST', path, params, body ?? {})
const seg = encodeURIComponent

/** Throw an Error whose message is human readable (and lists every server problem). */
export function describeError(err) {
  const e = parseApiError(err)
  return e.problems.length ? `${e.message}\n- ${e.problems.join('\n- ')}` : e.message
}

// reads
export const getOverview = project => get('/overview', { project })
export const getTask = id => get(`/tasks/${seg(id)}`)
export const getRoles = () => get('/roles')
export const getDrafts = () => get('/roles/drafts')
export const getPresets = () => get('/roles/presets')
export const getRoleDiff = name => get(`/roles/${seg(name)}/diff`)
export const getPolicy = project => get('/policy', { project })
export const getNotify = () => get('/notify')

// tasks
export const createTask = body => post('/tasks', body)
export const updateDraft = (id, changes) => post(`/tasks/${seg(id)}/edit`, { changes })
export const startTask = id => post(`/tasks/${seg(id)}/start`)
export const answerTask = (id, text) => post(`/tasks/${seg(id)}/answer`, { text })
export const acceptTask = (id, note) => post(`/tasks/${seg(id)}/accept`, { note: note || '' })
export const rejectTask = (id, findings) => post(`/tasks/${seg(id)}/reject`, { findings })
export const cancelTask = (id, reason) => post(`/tasks/${seg(id)}/cancel`, { reason })
export const resumeTask = (id, confirm) => post(`/tasks/${seg(id)}/resume`, { confirm })

// roles
export const saveRoleDraft = role => post('/roles/drafts', { role })
export const approveRole = (name, confirm) => post(`/roles/${seg(name)}/approve`, { confirm })
export const retireRole = (name, confirm) => post(`/roles/${seg(name)}/retire`, { confirm })
export const draftWorker = (name, spec) => post(`/roles/${seg(name)}/worker`, spec)

// project / pipelines / settings
export const ensureBoard = slug => post(`/projects/${seg(slug)}/board`)
export const savePipeline = (project, name, stages, description) =>
  post('/pipelines', { project, name, stages, description: description || '' })
export const savePolicy = (project, policy) => post('/policy', { project, policy })
export const saveNotify = config => post('/notify', { config })
export const getSettings = () => get('/settings')
export const saveSettings = settings => post('/settings', { settings })
