// Right-hand detail panel for one orch task: header, stage dots, actions, runs, chain.

import {
  Badge, Button, Codicon, ConfirmDialog, CopyButton, DisclosureCaret, Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, ErrorState, Input, LogView, RowButton, ScrollArea, Textarea, useQuery, useQueryClient
} from '@hermes/plugin-sdk'
import { useEffect, useState } from 'react'

import { acceptTask, answerTask, cancelTask, getTask, rejectTask, resumeTask, startTask, updateDraft } from '../api.js'
import { briefsFormToPayload, briefsToForm, laneOf, outcomeTone, runDuration, stageDots, statusLabel } from '../logic.js'
import { TaskFields } from './BoardView.jsx'
import { ago, errorText, Field, mustMatch, Problems, QK, S, Spinner, useAction } from './common.jsx'

const DOT_COLOR = {
  pass: 'var(--ui-green)',
  current: 'var(--ui-blue)',
  pending: 'var(--ui-stroke-primary)',
  fail: 'var(--ui-red)'
}
const STATUS_TONE = { draft: 'outline', running: 'default', waiting_cto: 'warn', review: 'warn', blocked: 'destructive', done: 'success', cancelled: 'muted' }

function Dots({ task, runs }) {
  const dots = stageDots(task, runs)
  return (
    <div style={{ ...S.rowWrap, gap: 10 }}>
      {(task.stages || []).map((role, i) => (
        <div key={role} style={{ ...S.row, gap: 4 }} title={`${role}: ${dots[i]}`}>
          <span style={{ width: 9, height: 9, borderRadius: '50%', background: DOT_COLOR[dots[i]], display: 'inline-block' }} />
          <span style={{ ...S.muted, color: dots[i] === 'current' ? 'var(--ui-text-primary)' : undefined }}>{role}</span>
        </div>
      ))}
    </div>
  )
}

function StringList({ title, items }) {
  if (!items || items.length === 0) return null
  return (
    <div style={S.colTight}>
      <div style={S.label}>{title}</div>
      {items.map((x, i) => (
        <div key={i} style={S.text}>
          • {x}
        </div>
      ))}
    </div>
  )
}

function BriefText({ text }) {
  const [open, setOpen] = useState(false)
  const long = text.split('\n').length > 6 || text.length > 600
  return (
    <div style={S.colTight}>
      <div style={{ ...S.text, whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', ...(long && !open ? { maxHeight: '9em', overflow: 'hidden' } : {}) }}>{text}</div>
      {long ? (
        <button onClick={() => setOpen(o => !o)} style={{ background: 'none', border: 'none', padding: 0, cursor: 'pointer', color: 'var(--ui-accent)', font: 'inherit', fontSize: '0.7rem', alignSelf: 'flex-start' }} type="button">
          {open ? 'Show less' : 'Show more'}
        </button>
      ) : null}
    </div>
  )
}

function Briefs({ briefs, stages }) {
  const items = (stages || []).filter(role => briefs?.[role])
  if (items.length === 0) return null
  return (
    <div style={S.colTight}>
      <div style={S.section}>Briefs</div>
      {items.map(role => {
        const b = briefs[role]
        const where = b.source === 'file' ? `file ${b.file}${b.anchor ? `#${b.anchor}` : ''}` : b.source === 'text' ? 'text' : 'test commands only'
        return (
          <div key={role} style={S.card}>
            <div style={S.colTight}>
              <div style={S.row}>
                <span style={{ ...S.text, fontWeight: 500 }}>{role}</span>
                <span style={{ ...S.muted, ...S.mono, overflowWrap: 'anywhere' }}>{where}</span>
              </div>
              {b.text ? <BriefText text={b.text} /> : null}
              <StringList items={b.test_commands} title="Test commands" />
            </div>
          </div>
        )
      })}
    </div>
  )
}

function RunRow({ run }) {
  const [open, setOpen] = useState(false)
  const result = run.result || null
  const dur = runDuration(run)
  return (
    <div style={S.card}>
      <RowButton onClick={() => setOpen(o => !o)} style={{ ...S.rowBtn, ...S.row }}>
        <DisclosureCaret open={open} />
        <span style={{ ...S.mono, flex: 1, minWidth: 0 }}>
          {run.run_id} · {run.role} v{run.role_version ?? '?'}
        </span>
        <Badge variant={outcomeTone(run.outcome)}>{run.outcome || 'running'}</Badge>
        {dur ? <span style={S.muted}>{dur}</span> : null}
      </RowButton>
      {run.reason ? <div style={{ ...S.text, color: 'var(--ui-text-secondary)' }}>{run.reason}</div> : null}
      {open ? (
        <div style={S.col}>
          {result?.summary ? <div style={S.text}>{result.summary}</div> : <div style={S.faint}>No result summary.</div>}
          <StringList items={result?.findings} title="Findings" />
          <StringList items={result?.evidence} title="Evidence" />
          {run.stdout_tail ? (
            <div style={S.colTight}>
              <div style={S.label}>Output (tail)</div>
              <LogView className="max-h-48">{run.stdout_tail}</LogView>
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  )
}

function Chain({ chain }) {
  if (!chain) return null
  return (
    <div style={S.colTight}>
      {(chain.stages || []).map(s => (
        <div key={s.stage_index} style={S.row}>
          <Codicon name={s.valid ? 'pass' : 'circle-slash'} style={{ color: s.valid ? 'var(--ui-green)' : 'var(--ui-red)' }} />
          <span style={S.text}>
            {s.role}
            <span style={S.muted}> · {s.valid ? 'valid for the current commit' : 'not valid for the current commit'}</span>
          </span>
        </div>
      ))}
      {chain.valid ? null : <div style={S.muted}>{chain.reason}</div>}
    </div>
  )
}

/** Run a confirm-dialog action: readable error on failure, refresh orch queries either way. */
async function confirmed(qc, fn) {
  try {
    await fn()
  } catch (e) {
    throw new Error(errorText(e))
  } finally {
    qc.invalidateQueries({ queryKey: [QK] })
  }
}

function TypedConfirm({ open, onClose, title, description, expected, confirmLabel, onDo, destructive }) {
  const qc = useQueryClient()
  const [typed, setTyped] = useState('')
  return (
    <ConfirmDialog
      confirmLabel={confirmLabel}
      description={description}
      destructive={destructive}
      onClose={() => {
        setTyped('')
        onClose()
      }}
      onConfirm={async () => {
        mustMatch(typed, expected)
        await confirmed(qc, () => onDo(typed.trim()))
      }}
      open={open}
      title={title}
    >
      <Field hint={`Type ${expected} to confirm.`}>
        <Input autoFocus onChange={e => setTyped(e.target.value)} placeholder={expected} value={typed} />
      </Field>
    </ConfirmDialog>
  )
}

function EditDraftDialog({ open, onClose, task, pipelines, roles }) {
  const act = useAction()
  const initial = () => ({ title: task.title || '', body: task.body || '', acceptance: [...(task.acceptance || [])], pipeline: task.pipeline || '', briefs: briefsToForm(task.stages, task.briefs) })
  const [form, setForm] = useState(initial)

  useEffect(() => {
    if (open) {
      setForm(initial())
      act.clear()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open])

  const usable = pipelines.filter(p => !p.error)
  const chosen = usable.some(p => p.name === form.pipeline) ? form.pipeline : task.pipeline || ''
  const canSave = Boolean(form.title.trim()) && !act.busy

  const save = async () => {
    const changes = {
      title: form.title.trim(), body: form.body, acceptance: form.acceptance.map(a => a.trim()).filter(Boolean)
    }
    if (chosen && chosen !== task.pipeline) changes.pipeline = chosen
    const stages = usable.find(p => p.name === chosen)?.stages || task.stages || []
    changes.briefs = briefsFormToPayload(stages, form.briefs)
    const res = await act.run(() => updateDraft(task.task_id, changes))
    if (res.ok) onClose()
  }

  return (
    <Dialog onOpenChange={v => !v && !act.busy && onClose()} open={open}>
      <DialogContent className="max-w-2xl">
        <DialogHeader>
          <DialogTitle>Edit draft</DialogTitle>
          <DialogDescription>Changes apply before the task starts. Changing the pipeline resets its stages.</DialogDescription>
        </DialogHeader>
        <TaskFields disabled={act.busy} onChange={setForm} pipelines={pipelines} roles={roles} value={{ ...form, pipeline: chosen }} />
        <Problems message={act.error} problems={act.problems} />
        <DialogFooter>
          <Button disabled={act.busy} onClick={onClose} variant="ghost">
            Cancel
          </Button>
          <Button disabled={!canSave} onClick={save}>
            {act.busy ? 'Saving…' : 'Save'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function Actions({ task, background, lastReason, summary, pipelines, roles }) {
  const act = useAction()
  const qc = useQueryClient()
  const [answer, setAnswer] = useState('')
  const [note, setNote] = useState('')
  const [findings, setFindings] = useState([''])
  const [rejecting, setRejecting] = useState(false)
  const [resumeOpen, setResumeOpen] = useState(false)
  const [cancelOpen, setCancelOpen] = useState(false)
  const [editOpen, setEditOpen] = useState(false)
  const id = task.task_id
  const status = task.status
  const isDraft = laneOf({ status, run_count: summary?.run_count, active: background?.running === true }) === 'draft'
  const cleanFindings = findings.map(f => f.trim()).filter(Boolean)

  return (
    <div style={S.col}>
      {isDraft ? (
        <div style={S.colTight}>
          <div style={S.muted}>Draft — not started yet.</div>
          <div style={S.rowWrap}>
            <Button disabled={act.busy} onClick={() => act.run(() => startTask(id))} size="sm">
              {act.busy ? 'Starting…' : 'Start'}
            </Button>
            {status === 'draft' ? (
              <Button disabled={act.busy} onClick={() => setEditOpen(true)} size="sm" variant="outline">
                Edit
              </Button>
            ) : null}
          </div>
        </div>
      ) : null}

      {status === 'running' && !isDraft ? (
        background?.running ? (
          <Spinner label={`Working… (stage ${task.stage_role || task.stages?.[task.stage_index] || '?'})`} />
        ) : (
          <div style={S.colTight}>
            <div style={S.muted}>Waiting to start — no background run is active.</div>
            <div>
              <Button disabled={act.busy} onClick={() => act.run(() => startTask(id))} size="sm">
                {act.busy ? 'Starting…' : 'Start run'}
              </Button>
            </div>
          </div>
        )
      ) : null}

      {status === 'waiting_cto' ? (
        <div style={S.colTight}>
          <div style={S.label}>{task.pending_question?.role ? `Question from ${task.pending_question.role}` : 'Question'}</div>
          <div style={S.text}>{task.pending_question?.question || 'The worker needs an answer.'}</div>
          <Textarea disabled={act.busy} onChange={e => setAnswer(e.target.value)} placeholder="Your answer" rows={3} value={answer} />
          <div>
            <Button
              disabled={act.busy || !answer.trim()}
              onClick={async () => {
                const r = await act.run(async () => {
                  await answerTask(id, answer.trim())
                  await startTask(id)
                })
                if (r.ok) setAnswer('')
              }}
              size="sm"
            >
              {act.busy ? 'Sending…' : 'Answer'}
            </Button>
          </div>
        </div>
      ) : null}

      {status === 'review' ? (
        <div style={S.col}>
          <Field label="Accept (optional note)">
            <Input disabled={act.busy} onChange={e => setNote(e.target.value)} placeholder="Note" value={note} />
          </Field>
          <div style={S.rowWrap}>
            <Button disabled={act.busy} onClick={() => act.run(() => acceptTask(id, note.trim()))} size="sm">
              Accept
            </Button>
            <Button disabled={act.busy} onClick={() => setRejecting(r => !r)} size="sm" variant="outline">
              Reject…
            </Button>
          </div>
          {rejecting ? (
            <div style={S.colTight}>
              <div style={S.label}>What needs to change?</div>
              {findings.map((f, i) => (
                <div key={i} style={S.row}>
                  <Input disabled={act.busy} onChange={e => setFindings(findings.map((x, n) => (n === i ? e.target.value : x)))} style={{ flex: 1 }} value={f} />
                  <Button
                    aria-label="Remove finding"
                    disabled={act.busy || findings.length === 1}
                    onClick={() => setFindings(findings.filter((_, n) => n !== i))}
                    size="icon-xs"
                    variant="ghost"
                  >
                    <Codicon name="close" />
                  </Button>
                </div>
              ))}
              <div style={S.rowWrap}>
                <Button disabled={act.busy} onClick={() => setFindings([...findings, ''])} size="xs" variant="outline">
                  <Codicon name="add" />
                  Add finding
                </Button>
                <Button
                  disabled={act.busy || cleanFindings.length === 0}
                  onClick={async () => {
                    const r = await act.run(async () => {
                      await rejectTask(id, cleanFindings)
                      await startTask(id)
                    })
                    if (r.ok) {
                      setRejecting(false)
                      setFindings([''])
                    }
                  }}
                  size="xs"
                  variant="destructive"
                >
                  Send back
                </Button>
              </div>
            </div>
          ) : null}
        </div>
      ) : null}

      {status === 'blocked' ? (
        <div style={S.colTight}>
          <div style={S.label}>Blocked</div>
          <div style={S.text}>{lastReason || (task.last_findings?.length ? task.last_findings.join('; ') : 'See the runs below for details.')}</div>
          <div>
            <Button disabled={act.busy} onClick={() => setResumeOpen(true)} size="sm">
              Resume…
            </Button>
          </div>
        </div>
      ) : null}

      <Problems message={act.error} problems={act.problems} />

      {status !== 'done' && status !== 'cancelled' ? (
        <div>
          <Button disabled={act.busy} onClick={() => setCancelOpen(true)} size="sm" variant="outline">
            Cancel task
          </Button>
        </div>
      ) : null}

      <EditDraftDialog onClose={() => setEditOpen(false)} open={editOpen} pipelines={pipelines} roles={roles} task={task} />
      <TypedConfirm
        confirmLabel="Resume"
        description="Resuming resets the attempts for the current stage and starts it again."
        expected={id}
        onClose={() => setResumeOpen(false)}
        onDo={async typed => {
          await resumeTask(id, typed)
          await startTask(id)
        }}
        open={resumeOpen}
        title="Resume this task?"
      />
      <ConfirmDialog
        confirmLabel="Cancel task"
        cancelLabel="Keep it"
        description="The task stops and its Kanban card is archived. The worktree and run history are kept."
        destructive
        onClose={() => setCancelOpen(false)}
        onConfirm={async () => {
          await confirmed(qc, () => cancelTask(id, 'cancelled by the owner from Desktop'))
        }}
        open={cancelOpen}
        title="Cancel this task?"
      />
    </div>
  )
}

export function TaskPanel({ taskId, onClose, pipelines = [], roles = [] }) {
  const q = useQuery({
    queryKey: [QK, 'task', taskId],
    queryFn: () => getTask(taskId),
    refetchInterval: () => (typeof document !== 'undefined' && document.hidden ? false : 5000)
  })
  const d = q.data

  return (
    <div
      style={{
        width: '27rem', flex: '0 0 27rem', minHeight: 0, display: 'flex', flexDirection: 'column',
        borderLeft: '1px solid var(--ui-stroke-secondary)'
      }}
    >
      <div style={{ ...S.between, padding: '10px 12px', borderBottom: '1px solid var(--ui-stroke-secondary)' }}>
        <span style={S.section}>Task {taskId}</span>
        <Button aria-label="Close panel" onClick={onClose} size="icon-xs" variant="ghost">
          <Codicon name="close" />
        </Button>
      </div>
      <ScrollArea style={{ flex: 1, minHeight: 0 }}>
        <div style={{ ...S.col, padding: 12, gap: 16 }}>
          {q.isError ? <ErrorState description={errorText(q.error)} title="Could not load the task" /> : null}
          {q.isPending ? <Spinner label="Loading…" /> : null}
          {d ? (
            <>
              <div style={S.colTight}>
                <div style={{ fontSize: '0.95rem', fontWeight: 600, overflowWrap: 'anywhere' }}>{d.title}</div>
                <div style={S.rowWrap}>
                  <Badge variant={STATUS_TONE[d.status] || 'muted'}>{statusLabel(d.status)}</Badge>
                  {d.rework_count > 0 ? <Badge variant="warn">rework ×{d.rework_count}</Badge> : null}
                  <span style={S.muted}>updated {ago(d.updated_at)}</span>
                </div>
                {d.summary?.cto_resumes > 0 ? (
                  <div style={S.faint}>
                    {d.summary.cto_resume_limit == null
                      ? `Hermes resumed ${d.summary.cto_resumes} times (no limit)`
                      : `Hermes resumed ${d.summary.cto_resumes}/${d.summary.cto_resume_limit}`}
                  </div>
                ) : null}
                <div style={{ ...S.row, ...S.mono, color: 'var(--ui-text-secondary)' }}>
                  <Codicon name="git-branch" />
                  <span style={{ overflowWrap: 'anywhere' }}>{d.branch || '—'}</span>
                </div>
                {d.summary?.head10 ? (
                  <div style={{ ...S.row, ...S.mono, color: 'var(--ui-text-secondary)' }}>
                    <span>head {d.summary.head10}</span>
                    <CopyButton appearance="icon" buttonSize="icon-xs" label="Copy commit" text={d.summary.head10} />
                  </div>
                ) : null}
                <Dots runs={d.runs} task={d} />
              </div>

              <Actions background={d.background} pipelines={pipelines} roles={roles} summary={d.summary} lastReason={[...(d.runs || [])].reverse().find(r => r.reason)?.reason} task={{ ...d, stage_role: d.summary?.stage_role }} />

              {d.policy?.violations?.length ? <Problems message="Standing rules violated" problems={d.policy.violations} tone="warn" /> : null}

              <Briefs briefs={d.briefs} stages={d.stages} />

              <div style={S.colTight}>
                <div style={S.section}>Runs ({d.runs?.length || 0})</div>
                {(d.runs || []).length === 0 ? <div style={S.faint}>No runs yet.</div> : null}
                {[...(d.runs || [])].reverse().map(r => (
                  <RunRow key={r.run_id} run={r} />
                ))}
              </div>

              <div style={S.colTight}>
                <div style={S.section}>Chain</div>
                <Chain chain={d.chain} />
              </div>

              {d.body ? (
                <div style={S.colTight}>
                  <div style={S.section}>Description</div>
                  <div style={{ ...S.text, whiteSpace: 'pre-wrap' }}>{d.body}</div>
                  <StringList items={d.acceptance} title="Acceptance criteria" />
                </div>
              ) : null}
            </>
          ) : null}
        </div>
      </ScrollArea>
    </div>
  )
}
