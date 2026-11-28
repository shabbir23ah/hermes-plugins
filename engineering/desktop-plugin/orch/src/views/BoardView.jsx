// Board tab: lanes of orch tasks + the "New task" dialog. Click a card -> onSelect(task_id).

import {
  Badge, Button, Codicon, Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
  EmptyState, Input, RowButton, ScrollArea, Select, SelectContent, SelectItem, SelectTrigger, SelectValue, Textarea
} from '@hermes/plugin-sdk'
import { useEffect, useState } from 'react'

import { createTask, ensureBoard, startTask } from '../api.js'
import { briefsFormToPayload, emptyBriefCard, groupTasks, LANES } from '../logic.js'
import { ago, Field, ListEditor, Problems, S, useAction } from './common.jsx'

const LANE_TONE = { draft: 'outline', running: 'default', waiting_cto: 'warn', review: 'warn', blocked: 'destructive', done: 'success' }
const DONE_VISIBLE = 5

const lane = { minWidth: 0, display: 'flex', flexDirection: 'column', gap: 8 }

const linkButton = {
  background: 'none', border: 'none', padding: 0, cursor: 'pointer', color: 'var(--ui-accent)', font: 'inherit', fontSize: '0.7rem'
}

export function TaskCard({ task, selected, onSelect }) {
  const total = task.stages?.length || 0
  const chip = task.stage_role ? `${task.stage_role} ${(task.stage_index || 0) + 1}/${total}` : null
  const style = {
    ...S.card,
    ...S.rowBtn,
    cursor: 'pointer',
    ...(selected ? { borderColor: 'var(--ui-accent)' } : {})
  }
  return (
    <RowButton onClick={() => onSelect(task.task_id)} style={style}>
      <div style={{ ...S.text, fontWeight: 500, minWidth: 0, overflowWrap: 'anywhere' }}>{task.title || '(untitled)'}</div>
      <div style={{ ...S.rowWrap, marginTop: 4 }}>
        {chip ? <Badge variant="outline">{chip}</Badge> : null}
        {task.rework_count > 0 ? <Badge variant="warn">rework ×{task.rework_count}</Badge> : null}
        {task.pending_question ? <Badge variant="warn">question</Badge> : null}
      </div>
      <div style={{ ...S.between, marginTop: 4 }}>
        <span style={S.muted}>{task.task_id}</span>
        <span style={S.muted}>{ago(task.updated_at)}</span>
      </div>
    </RowButton>
  )
}

function Lanes({ groups, selectedId, onSelect }) {
  const [showAllDone, setShowAllDone] = useState(false)
  return (
    <ScrollArea style={{ flex: 1, minHeight: 0 }}>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(8.5rem, 1fr))', gap: 10, padding: 12, alignItems: 'start' }}>
        {LANES.map(l => {
          const all = groups[l.id]
          const hidden = l.id === 'done' && !showAllDone ? Math.max(0, all.length - DONE_VISIBLE) : 0
          const shown = hidden ? all.slice(0, DONE_VISIBLE) : all
          return (
            <div key={l.id} style={lane}>
              <div style={{ ...S.row, ...S.section }}>
                <span>{l.label}</span>
                <Badge variant={all.length ? LANE_TONE[l.id] : 'muted'}>{all.length}</Badge>
              </div>
              {all.length === 0 ? (
                <div style={S.faint}>—</div>
              ) : (
                shown.map(t => <TaskCard key={t.task_id} onSelect={onSelect} selected={t.task_id === selectedId} task={t} />)
              )}
              {l.id === 'done' && all.length > DONE_VISIBLE ? (
                <button onClick={() => setShowAllDone(v => !v)} style={{ ...linkButton, alignSelf: 'flex-start' }} type="button">
                  {showAllDone ? 'Show fewer' : `Show all (${all.length})`}
                </button>
              ) : null}
            </div>
          )
        })}
      </div>
    </ScrollArea>
  )
}

function CancelledList({ tasks, selectedId, onSelect }) {
  return (
    <div style={{ ...S.colTight, padding: '8px 16px', borderTop: '1px solid var(--ui-stroke-secondary)', maxHeight: '30%', overflowY: 'auto' }}>
      <div style={S.section}>Cancelled</div>
      {tasks.map(t => (
        <RowButton
          key={t.task_id}
          onClick={() => onSelect(t.task_id)}
          style={{ ...S.rowBtn, ...S.between, cursor: 'pointer', ...(t.task_id === selectedId ? { color: 'var(--ui-accent)' } : {}) }}
        >
          <span style={{ ...S.text, minWidth: 0 }}>{t.title || '(untitled)'}</span>
          <span style={S.muted}>{t.task_id}</span>
        </RowButton>
      ))}
    </div>
  )
}

const BRIEF_PLACEHOLDER = { dev: 'What to implement', audit: 'What to check', qa: 'How and what to test' }

function BriefCard({ role, access, card, onChange, disabled }) {
  const c = card || emptyBriefCard()
  const set = patch => onChange({ ...c, ...patch })
  return (
    <div style={S.card}>
      <div style={S.colTight}>
        <div style={S.row}>
          <span style={{ ...S.text, fontWeight: 500 }}>{role}</span>
          {access ? <Badge variant="outline">{access}</Badge> : null}
          <div style={{ flex: 1 }} />
          <Select disabled={disabled} onValueChange={mode => set({ mode })} value={c.mode}>
            <SelectTrigger style={{ width: '9rem' }}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="text">Text</SelectItem>
              <SelectItem value="file">File in repo</SelectItem>
            </SelectContent>
          </Select>
        </div>
        {c.mode === 'file' ? (
          <Input disabled={disabled} onChange={e => set({ file: e.target.value })} placeholder="docs/plans/x.md#section" style={S.mono} value={c.file} />
        ) : (
          <Textarea disabled={disabled} onChange={e => set({ text: e.target.value })} placeholder={BRIEF_PLACEHOLDER[role] || 'What this stage must do'} rows={3} value={c.text} />
        )}
        {access === 'test-only' ? (
          <Field hint="`{base}` and `{head}` are replaced with the task's commits" label="Test commands">
            <ListEditor addLabel="Add command" disabled={disabled} items={c.test_commands} mono onChange={test_commands => set({ test_commands })} placeholder="bash scripts/qa.sh {base} {head}" />
          </Field>
        ) : null}
      </div>
    </div>
  )
}

/** Title / description / acceptance / pipeline / stage briefs shared by the New-task and Edit-draft dialogs. */
export function TaskFields({ value, onChange, pipelines, roles = [], disabled }) {
  const usable = pipelines.filter(p => !p.error)
  const chosen = usable.some(p => p.name === value.pipeline) ? value.pipeline : usable[0]?.name || ''
  const stages = usable.find(p => p.name === chosen)?.stages || []
  const set = patch => onChange({ ...value, ...patch })
  return (
    <>
      <Field label="Title">
        <Input disabled={disabled} onChange={e => set({ title: e.target.value })} value={value.title} />
      </Field>
      <Field label="Description">
        <Textarea disabled={disabled} onChange={e => set({ body: e.target.value })} rows={5} value={value.body} />
      </Field>
      <Field label="Acceptance criteria">
        <ListEditor addLabel="Add criterion" disabled={disabled} items={value.acceptance} onChange={acceptance => set({ acceptance })} placeholder="What must be true when this is done?" />
      </Field>
      <Field label="Pipeline">
        <Select disabled={disabled || usable.length === 0} onValueChange={pipeline => set({ pipeline })} value={chosen}>
          <SelectTrigger>
            <SelectValue placeholder="Choose a pipeline" />
          </SelectTrigger>
          <SelectContent>
            {usable.map(p => (
              <SelectItem key={p.name} value={p.name}>
                {p.name} — {(p.stages || []).join(' → ')}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </Field>
      {stages.length ? (
        <Field hint="Empty = the role works from its expert instructions only." label="Stage briefs">
          <div style={S.col}>
            {stages.map(role => (
              <BriefCard
                access={roles.find(r => r.name === role)?.access}
                card={value.briefs?.[role]}
                disabled={disabled}
                key={role}
                onChange={card => set({ briefs: { ...(value.briefs || {}), [role]: card } })}
                role={role}
              />
            ))}
          </div>
        </Field>
      ) : null}
    </>
  )
}

function NewTaskDialog({ open, onClose, project, pipelines, roles, onCreated }) {
  const usable = pipelines.filter(p => !p.error)
  const [form, setForm] = useState({ title: '', body: '', acceptance: [], pipeline: '', briefs: {} })
  const act = useAction()

  useEffect(() => {
    if (open) {
      setForm({ title: '', body: '', acceptance: [], pipeline: usable[0]?.name || '', briefs: {} })
      act.clear()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open])

  const chosen = usable.some(p => p.name === form.pipeline) ? form.pipeline : usable[0]?.name || ''
  const canCreate = Boolean(form.title.trim() && chosen) && !act.busy

  const create = async start => {
    const stages = usable.find(p => p.name === chosen)?.stages || []
    const briefs = briefsFormToPayload(stages, form.briefs)
    const res = await act.run(async () => {
      const created = await createTask({
        project: project.slug, title: form.title.trim(), body: form.body,
        acceptance: form.acceptance.map(a => a.trim()).filter(Boolean), pipeline: chosen, start,
        ...(Object.keys(briefs).length ? { briefs } : {})
      })
      onCreated(created.task_id)
      if (start) await startTask(created.task_id)
      return created
    })
    if (res.ok) onClose()
  }

  return (
    <Dialog onOpenChange={v => !v && !act.busy && onClose()} open={open}>
      <DialogContent className="max-w-2xl">
        <DialogHeader>
          <DialogTitle>New task</DialogTitle>
          <DialogDescription>Save as draft to review it first, or start it now.</DialogDescription>
        </DialogHeader>
        {usable.length === 0 ? (
          <Problems message="This project has no pipeline yet. Create one in the Pipelines tab first." tone="warn" />
        ) : null}
        <TaskFields disabled={act.busy} onChange={setForm} pipelines={pipelines} roles={roles} value={form} />
        <Problems message={act.error} problems={act.problems} />
        <DialogFooter>
          <Button disabled={act.busy} onClick={onClose} variant="ghost">
            Cancel
          </Button>
          <Button disabled={!canCreate} onClick={() => create(false)} variant="outline">
            Save as draft
          </Button>
          <Button disabled={!canCreate} onClick={() => create(true)}>
            {act.busy ? 'Creating…' : 'Create and start'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

export function BoardView({ project, overview, selectedId, onSelect }) {
  const [open, setOpen] = useState(false)
  const [showCancelled, setShowCancelled] = useState(false)
  const board = useAction()

  if (!project.board) {
    return (
      <div style={{ ...S.col, ...S.page, alignItems: 'center' }}>
        <EmptyState description="Engineering tasks live on a Kanban board owned by this project." title={`${project.name} has no board yet`} />
        <Button disabled={board.busy} onClick={() => board.run(() => ensureBoard(project.slug))}>
          <Codicon name="add" />
          {board.busy ? 'Creating…' : 'Create board'}
        </Button>
        <Problems message={board.error} problems={board.problems} />
      </div>
    )
  }

  const tasks = overview?.tasks || []
  const groups = groupTasks(tasks)
  const cancelled = groups.cancelled
  const pipelines = overview?.pipelines || []
  const hasPipeline = pipelines.some(p => !p.error)

  return (
    <div style={{ display: 'flex', flexDirection: 'column', flex: 1, minHeight: 0 }}>
      <div style={{ ...S.between, padding: '10px 16px 0' }}>
        <span style={S.muted}>
          Board {project.board} · refreshes every 5 s
          {cancelled.length > 0 ? (
            <>
              {' · '}
              <button onClick={() => setShowCancelled(v => !v)} style={linkButton} type="button">
                {cancelled.length} cancelled
              </button>
            </>
          ) : null}
          {!hasPipeline && overview ? ' · no pipeline yet — create one in Pipelines to add tasks' : ''}
        </span>
        <Button disabled={!hasPipeline} onClick={() => setOpen(true)} size="sm">
          <Codicon name="add" />
          New task
        </Button>
      </div>
      {tasks.length === 0 ? (
        <EmptyState description="Create a task and the pipeline starts working on it." title="No tasks yet" />
      ) : (
        <Lanes groups={groups} onSelect={onSelect} selectedId={selectedId} />
      )}
      {showCancelled && cancelled.length > 0 ? <CancelledList onSelect={onSelect} selectedId={selectedId} tasks={cancelled} /> : null}
      <NewTaskDialog onClose={() => setOpen(false)} onCreated={onSelect} open={open} pipelines={pipelines} project={project} roles={overview?.roles || []} />
    </div>
  )
}
