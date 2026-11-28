// Team tab: active roles, role detail/editor, worker change, drafts awaiting approval.

import {
  Badge, Button, Codicon, ConfirmDialog, Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
  EmptyState, ErrorState, Input, LogView, RowButton, Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
  Textarea, useQuery, useQueryClient
} from '@hermes/plugin-sdk'
import { useEffect, useState } from 'react'

import { approveRole, draftWorker, getDrafts, getPresets, getRoleDiff, getRoles, retireRole, saveRoleDraft } from '../api.js'
import { ACCESS_LEVELS, buildRolePayload, EFFORTS, emptyRoleForm, roleToForm, validateRoleForm, workerLabel } from '../logic.js'
import { DiffText, errorText, Field, ListEditor, mustMatch, Problems, QK, S, useAction } from './common.jsx'

const ACCESS_TONE = { write: 'warn', 'test-only': 'default', 'read-only': 'muted' }
const DEFAULT = '__default__'
const POLL = 10_000

export function useRoles() {
  return useQuery({ queryKey: [QK, 'roles'], queryFn: getRoles, refetchInterval: POLL })
}

export function useDrafts() {
  return useQuery({ queryKey: [QK, 'drafts'], queryFn: getDrafts, refetchInterval: POLL })
}

function TextBlock({ label, text }) {
  return (
    <div style={S.colTight}>
      <div style={S.label}>{label}</div>
      <LogView className="max-h-48">{text || '—'}</LogView>
    </div>
  )
}

function Fact({ label, value }) {
  return (
    <div style={S.colTight}>
      <div style={S.label}>{label}</div>
      <div style={S.text}>{value === undefined || value === null || value === '' ? '—' : String(value)}</div>
    </div>
  )
}

// ---- change worker --------------------------------------------------------

function WorkerDialog({ role, onClose }) {
  const presets = useQuery({ queryKey: [QK, 'presets'], queryFn: getPresets, staleTime: 60_000 })
  const names = Object.keys(presets.data || {})
  const [choice, setChoice] = useState('')
  const [harness, setHarness] = useState('codex')
  const [model, setModel] = useState('')
  const [provider, setProvider] = useState('')
  const [effort, setEffort] = useState(DEFAULT)
  const act = useAction()

  useEffect(() => {
    if (role) {
      setChoice('')
      setHarness(role.harness === 'command' ? 'codex' : role.harness || 'codex')
      setModel(role.model || '')
      setProvider(role.provider || '')
      setEffort(role.effort || DEFAULT)
      act.clear()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [role?.name])

  if (!role) return null
  const custom = choice === 'custom'
  const ready = custom ? Boolean(model.trim()) : Boolean(choice)

  const save = async () => {
    const spec = custom
      ? {
          harness, model: model.trim(),
          ...(harness === 'hermes' && provider.trim() ? { provider: provider.trim() } : {}),
          ...(effort !== DEFAULT ? { effort } : {})
        }
      : { preset: choice }
    const r = await act.run(() => draftWorker(role.name, spec))
    if (r.ok) onClose(true)
  }

  return (
    <Dialog onOpenChange={v => !v && !act.busy && onClose(false)} open>
      <DialogContent className="max-w-lg">
        <DialogHeader>
          <DialogTitle>Change worker for {role.name}</DialogTitle>
          <DialogDescription>
            Currently {workerLabel(role) || 'unknown'}. This creates a draft that stays inactive until you approve it.
          </DialogDescription>
        </DialogHeader>
        {presets.isError ? <Problems message={errorText(presets.error)} /> : null}
        <Field label="Worker">
          <Select disabled={act.busy} onValueChange={setChoice} value={choice}>
            <SelectTrigger>
              <SelectValue placeholder="Choose a preset or custom" />
            </SelectTrigger>
            <SelectContent>
              {names.map(n => (
                <SelectItem key={n} value={n}>
                  {n} — {workerLabel(presets.data[n])}
                </SelectItem>
              ))}
              <SelectItem value="custom">Custom…</SelectItem>
            </SelectContent>
          </Select>
        </Field>
        {custom ? (
          <>
            <Field label="Harness">
              <Select disabled={act.busy} onValueChange={setHarness} value={harness}>
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {['codex', 'devin', 'hermes'].map(h => (
                    <SelectItem key={h} value={h}>
                      {h}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </Field>
            <Field label="Model">
              <Input disabled={act.busy} onChange={e => setModel(e.target.value)} value={model} />
            </Field>
            {harness === 'hermes' ? (
              <Field label="Provider (optional)">
                <Input disabled={act.busy} onChange={e => setProvider(e.target.value)} value={provider} />
              </Field>
            ) : null}
            <Field label="Effort">
              <Select disabled={act.busy} onValueChange={setEffort} value={effort}>
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value={DEFAULT}>Role default</SelectItem>
                  {EFFORTS.map(x => (
                    <SelectItem key={x} value={x}>
                      {x}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </Field>
          </>
        ) : null}
        <Problems message={act.error} problems={act.problems} />
        <DialogFooter>
          <Button disabled={act.busy} onClick={() => onClose(false)} variant="ghost">
            Cancel
          </Button>
          <Button disabled={!ready || act.busy} onClick={save}>
            {act.busy ? 'Saving…' : 'Create draft'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

// ---- role form (new / edit as draft) ----------------------------------------

export function RoleFormDialog({ initial, isNew, onClose }) {
  const [form, setForm] = useState(() => (initial ? roleToForm(initial) : emptyRoleForm()))
  const [tried, setTried] = useState(false)
  const act = useAction()
  const set = patch => setForm(f => ({ ...f, ...patch }))
  const local = validateRoleForm(form)
  const testOnly = form.access === 'test-only'

  const save = async () => {
    setTried(true)
    if (local.length) return
    const r = await act.run(() => saveRoleDraft(buildRolePayload(form)))
    if (r.ok) onClose(true)
  }

  return (
    <Dialog onOpenChange={v => !v && !act.busy && onClose(false)} open>
      <DialogContent className="max-w-2xl">
        <DialogHeader>
          <DialogTitle>{isNew ? 'New role' : `Edit ${form.name} as draft`}</DialogTitle>
          <DialogDescription>Saved as a draft. It stays inactive until you approve it.</DialogDescription>
        </DialogHeader>
        <Field hint="Lowercase letters, digits and dashes." label="Name">
          <Input disabled={act.busy || !isNew} onChange={e => set({ name: e.target.value })} value={form.name} />
        </Field>
        <Field label="Description (one line)">
          <Input disabled={act.busy} onChange={e => set({ description: e.target.value })} value={form.description} />
        </Field>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
          <Field label="Harness">
            <Select disabled={act.busy} onValueChange={v => set({ harness: v })} value={form.harness}>
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {['codex', 'devin', 'hermes', 'command'].map(h => (
                  <SelectItem key={h} value={h}>
                    {h}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </Field>
          <Field label="Access">
            <Select disabled={act.busy} onValueChange={v => set({ access: v })} value={form.access}>
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {ACCESS_LEVELS.map(a => (
                  <SelectItem key={a} value={a}>
                    {a}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </Field>
          <Field label="Model">
            <Input disabled={act.busy} onChange={e => set({ model: e.target.value })} value={form.model} />
          </Field>
          <Field label="Effort">
            <Select disabled={act.busy} onValueChange={v => set({ effort: v === DEFAULT ? '' : v })} value={form.effort || DEFAULT}>
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={DEFAULT}>Default (medium)</SelectItem>
                {EFFORTS.map(x => (
                  <SelectItem key={x} value={x}>
                    {x}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </Field>
          {form.harness === 'hermes' ? (
            <Field label="Provider">
              <Input disabled={act.busy} onChange={e => set({ provider: e.target.value })} value={form.provider} />
            </Field>
          ) : null}
          <Field label="Max attempts (1-10)">
            <Input disabled={act.busy} inputMode="numeric" onChange={e => set({ max_attempts: e.target.value })} value={form.max_attempts} />
          </Field>
          <Field label="Timeout in seconds (60-14400)">
            <Input disabled={act.busy} inputMode="numeric" onChange={e => set({ timeout_s: e.target.value })} value={form.timeout_s} />
          </Field>
        </div>
        <Field label="Soul">
          <Textarea disabled={act.busy} onChange={e => set({ soul: e.target.value })} rows={4} value={form.soul} />
        </Field>
        <Field label="Instructions">
          <Textarea disabled={act.busy} onChange={e => set({ instructions: e.target.value })} rows={6} value={form.instructions} />
        </Field>
        {testOnly ? (
          <Field label="Test commands">
            <ListEditor addLabel="Add command" disabled={act.busy} items={form.test_commands} mono onChange={v => set({ test_commands: v })} placeholder="pytest -q" />
          </Field>
        ) : null}
        {form.harness === 'command' ? (
          <Field label="Command (one argument per row)">
            <ListEditor addLabel="Add argument" disabled={act.busy} items={form.command} mono onChange={v => set({ command: v })} />
          </Field>
        ) : null}
        <Field hint="Names of environment variables passed to the worker, e.g. ANTHROPIC_TOKEN." label="Env keys">
          <ListEditor addLabel="Add env key" disabled={act.busy} items={form.env_keys} mono onChange={v => set({ env_keys: v })} placeholder="NAME_OF_VARIABLE" />
        </Field>
        {tried && local.length ? <Problems message="Fix these first:" problems={local} /> : null}
        <Problems message={act.error} problems={act.problems} />
        <DialogFooter>
          <Button disabled={act.busy} onClick={() => onClose(false)} variant="ghost">
            Cancel
          </Button>
          <Button disabled={act.busy} onClick={save}>
            {act.busy ? 'Saving…' : 'Save as draft'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

// ---- role detail ----------------------------------------------------------

function RoleDetail({ role, onClose, onChangeWorker, onEdit, onRetired }) {
  const qc = useQueryClient()
  const [typed, setTyped] = useState('')
  const [retireOpen, setRetireOpen] = useState(false)
  return (
    <Dialog onOpenChange={v => !v && onClose()} open>
      <DialogContent className="max-w-2xl">
        <DialogHeader>
          <DialogTitle>
            {role.name} <span style={S.muted}>v{role.version}</span>
          </DialogTitle>
          <DialogDescription>{role.description}</DialogDescription>
        </DialogHeader>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 12 }}>
          <Fact label="Worker" value={workerLabel(role)} />
          <Fact label="Access" value={role.access} />
          <Fact label="Effort" value={role.effort} />
          <Fact label="Provider" value={role.provider} />
          <Fact label="Max attempts" value={role.max_attempts} />
          <Fact label="Timeout (s)" value={role.timeout_s} />
        </div>
        <TextBlock label="Soul" text={role.soul} />
        <TextBlock label="Instructions" text={role.instructions} />
        {role.test_commands?.length ? <TextBlock label="Test commands" text={role.test_commands.join('\n')} /> : null}
        {role.env_keys?.length ? <Fact label="Env keys" value={role.env_keys.join(', ')} /> : null}
        <DialogFooter>
          <Button onClick={() => setRetireOpen(true)} variant="outline">
            Retire
          </Button>
          <Button onClick={onChangeWorker} variant="secondary">
            Change worker
          </Button>
          <Button onClick={onEdit}>Edit (as draft)</Button>
        </DialogFooter>
        <ConfirmDialog
          confirmLabel="Retire role"
          description="A retired role can no longer be used in pipelines. Type the role name to confirm."
          destructive
          onClose={() => {
            setTyped('')
            setRetireOpen(false)
          }}
          onConfirm={async () => {
            mustMatch(typed, role.name)
            try {
              await retireRole(role.name, typed.trim())
            } catch (e) {
              throw new Error(errorText(e))
            }
            qc.invalidateQueries({ queryKey: [QK] })
            onRetired()
          }}
          open={retireOpen}
          title={`Retire ${role.name}?`}
        >
          <Input autoFocus onChange={e => setTyped(e.target.value)} placeholder={role.name} value={typed} />
        </ConfirmDialog>
      </DialogContent>
    </Dialog>
  )
}

// ---- drafts ---------------------------------------------------------------

function DraftCard({ draft }) {
  const [open, setOpen] = useState(false)
  const [typed, setTyped] = useState('')
  const qc = useQueryClient()
  const broken = Boolean(draft.error)
  const diff = useQuery({ queryKey: [QK, 'diff', draft.name], queryFn: () => getRoleDiff(draft.name), enabled: !broken })
  return (
    <div style={S.card}>
      <div style={S.between}>
        <div style={S.row}>
          <span style={{ ...S.text, fontWeight: 600 }}>{draft.name}</span>
          {broken ? <Badge variant="destructive">invalid</Badge> : <Badge variant="warn">draft</Badge>}
          {!broken ? <span style={S.muted}>{workerLabel(draft)} · {draft.access}</span> : null}
        </div>
        {broken ? null : (
          <Button onClick={() => setOpen(true)} size="xs">
            Approve…
          </Button>
        )}
      </div>
      {broken ? <Problems message={draft.error} /> : null}
      {!broken && diff.isPending ? <div style={S.faint}>Loading diff…</div> : null}
      {diff.isError ? <Problems message={errorText(diff.error)} /> : null}
      {diff.data ? (
        <LogView className="max-h-48">
          <DiffText text={diff.data.diff} />
        </LogView>
      ) : null}
      <ConfirmDialog
        confirmLabel="Approve"
        description={`Approving makes ${draft.name} active, replacing the current version. Type the role name to confirm.`}
        onClose={() => {
          setTyped('')
          setOpen(false)
        }}
        onConfirm={async () => {
          mustMatch(typed, draft.name)
          try {
            await approveRole(draft.name, typed.trim())
          } catch (e) {
            throw new Error(errorText(e))
          } finally {
            qc.invalidateQueries({ queryKey: [QK] })
          }
        }}
        open={open}
        title={`Approve ${draft.name}?`}
      >
        <Input autoFocus onChange={e => setTyped(e.target.value)} placeholder={draft.name} value={typed} />
      </ConfirmDialog>
    </div>
  )
}

// ---- tab ------------------------------------------------------------------

export function TeamView() {
  const roles = useRoles()
  const drafts = useDrafts()
  const [selected, setSelected] = useState(null)
  const [mode, setMode] = useState(null) // null | 'detail' | 'worker' | 'edit' | 'new'

  const list = (roles.data || []).filter(r => !r.error)
  const broken = (roles.data || []).filter(r => r.error)
  const role = list.find(r => r.name === selected) || null

  const close = () => {
    setMode(null)
    setSelected(null)
  }

  if (roles.isError) return <ErrorState description={errorText(roles.error)} title="Could not load roles" />

  return (
    <div style={S.page}>
      <div style={S.between}>
        <div style={S.muted}>Drafts made by Hermes or by you stay inactive until you approve them.</div>
        <Button onClick={() => setMode('new')} size="sm">
          <Codicon name="add" />
          New role
        </Button>
      </div>

      <div style={S.colTight}>
        <div style={S.section}>Active roles ({list.length})</div>
        {roles.isPending ? <div style={S.faint}>Loading…</div> : null}
        {!roles.isPending && list.length === 0 ? <EmptyState description="Create a role to start building pipelines." title="No active roles" /> : null}
        {list.map(r => (
          <RowButton
            key={r.name}
            onClick={() => {
              setSelected(r.name)
              setMode('detail')
            }}
            style={{ ...S.card, ...S.rowBtn, cursor: 'pointer', flexDirection: 'row', alignItems: 'center', gap: 12 }}
          >
            <span style={{ ...S.text, fontWeight: 600, flex: '0 0 9rem' }}>{r.name}</span>
            <span style={{ ...S.muted, flex: '0 0 12rem' }}>{workerLabel(r)}</span>
            <Badge variant={ACCESS_TONE[r.access] || 'muted'}>{r.access}</Badge>
            <span style={S.muted}>v{r.version}</span>
            <span style={{ ...S.muted, flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{r.description}</span>
          </RowButton>
        ))}
        {broken.map(r => (
          <Problems key={r.name} message={`${r.name}: ${r.error}`} />
        ))}
      </div>

      <div style={S.colTight}>
        <div style={S.section}>Drafts awaiting approval ({(drafts.data || []).length})</div>
        {drafts.isError ? <Problems message={errorText(drafts.error)} /> : null}
        {drafts.data && drafts.data.length === 0 ? <div style={S.faint}>No pending drafts.</div> : null}
        {(drafts.data || []).map(d => (
          <DraftCard draft={d} key={d.name} />
        ))}
      </div>

      {role && mode === 'detail' ? (
        <RoleDetail onChangeWorker={() => setMode('worker')} onClose={close} onEdit={() => setMode('edit')} onRetired={close} role={role} />
      ) : null}
      {role && mode === 'worker' ? <WorkerDialog onClose={() => close()} role={role} /> : null}
      {role && mode === 'edit' ? <RoleFormDialog initial={role} isNew={false} onClose={() => close()} /> : null}
      {mode === 'new' ? <RoleFormDialog isNew onClose={() => close()} /> : null}
    </div>
  )
}

export function DraftBadgeCount() {
  const drafts = useDrafts()
  const n = (drafts.data || []).filter(d => !d.error).length
  return n > 0 ? <Badge variant="warn">{n}</Badge> : null
}
