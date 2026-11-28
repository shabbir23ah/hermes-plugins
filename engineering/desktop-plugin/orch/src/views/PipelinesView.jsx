// Pipelines tab: list + editor (ordered role stages).

import {
  Badge, Button, Codicon, Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, EmptyState, Input,
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue
} from '@hermes/plugin-sdk'
import { useState } from 'react'

import { savePipeline } from '../api.js'
import { pipelineStagesValid } from '../logic.js'
import { Field, Problems, S, useAction } from './common.jsx'

function StageChips({ stages }) {
  return (
    <div style={S.rowWrap}>
      {(stages || []).map((s, i) => (
        <span key={`${s}-${i}`} style={S.row}>
          {i > 0 ? <Codicon name="arrow-right" style={{ color: 'var(--ui-text-quaternary)' }} /> : null}
          <Badge variant="outline">{s}</Badge>
        </span>
      ))}
    </div>
  )
}

function PipelineDialog({ initial, project, roles, onClose }) {
  const isNew = !initial
  const [name, setName] = useState(initial?.name || '')
  const [description, setDescription] = useState(initial?.description || '')
  const [stages, setStages] = useState(initial?.stages?.length ? [...initial.stages] : [''])
  const act = useAction()
  const active = roles.filter(r => !r.error)
  const local = pipelineStagesValid(stages, active)
  const nameOk = /^[a-z0-9][a-z0-9-]{1,40}$/.test(name)

  const move = (i, d) => {
    const j = i + d
    if (j < 0 || j >= stages.length) return
    const next = [...stages]
    ;[next[i], next[j]] = [next[j], next[i]]
    setStages(next)
  }

  const save = async () => {
    const r = await act.run(() => savePipeline(project.slug, name, stages, description.trim()))
    if (r.ok) onClose()
  }

  return (
    <Dialog onOpenChange={v => !v && !act.busy && onClose()} open>
      <DialogContent className="max-w-xl">
        <DialogHeader>
          <DialogTitle>{isNew ? 'New pipeline' : `Edit ${initial.name}`}</DialogTitle>
          <DialogDescription>Stages run in order. The first stage writes code; the rest review or test it.</DialogDescription>
        </DialogHeader>
        <Field hint="Lowercase letters, digits and dashes." label="Name">
          <Input disabled={act.busy || !isNew} onChange={e => setName(e.target.value)} value={name} />
        </Field>
        <Field label="Description">
          <Input disabled={act.busy} onChange={e => setDescription(e.target.value)} value={description} />
        </Field>
        <Field label="Stages">
          <div style={S.colTight}>
            {stages.map((stage, i) => (
              <div key={i} style={S.row}>
                <span style={{ ...S.muted, width: '1.2rem' }}>{i + 1}</span>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <Select disabled={act.busy} onValueChange={v => setStages(stages.map((x, n) => (n === i ? v : x)))} value={stage}>
                    <SelectTrigger>
                      <SelectValue placeholder="Choose a role" />
                    </SelectTrigger>
                    <SelectContent>
                      {active.map(r => (
                        <SelectItem key={r.name} value={r.name}>
                          {r.name} ({r.access})
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
                <Button aria-label="Move up" disabled={act.busy || i === 0} onClick={() => move(i, -1)} size="icon-xs" variant="ghost">
                  <Codicon name="arrow-up" />
                </Button>
                <Button aria-label="Move down" disabled={act.busy || i === stages.length - 1} onClick={() => move(i, 1)} size="icon-xs" variant="ghost">
                  <Codicon name="arrow-down" />
                </Button>
                <Button aria-label="Remove stage" disabled={act.busy || stages.length === 1} onClick={() => setStages(stages.filter((_, n) => n !== i))} size="icon-xs" variant="ghost">
                  <Codicon name="close" />
                </Button>
              </div>
            ))}
            <div>
              <Button disabled={act.busy} onClick={() => setStages([...stages, ''])} size="xs" variant="outline">
                <Codicon name="add" />
                Add stage
              </Button>
            </div>
          </div>
        </Field>
        {local.length ? <Problems message="Heads up:" problems={local} tone="warn" /> : null}
        <Problems message={act.error} problems={act.problems} />
        <DialogFooter>
          <Button disabled={act.busy} onClick={onClose} variant="ghost">
            Cancel
          </Button>
          <Button disabled={act.busy || !nameOk || stages.some(s => !s)} onClick={save}>
            {act.busy ? 'Saving…' : 'Save pipeline'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

export function PipelinesView({ project, overview }) {
  const [editing, setEditing] = useState(null) // null | 'new' | pipeline
  const pipelines = overview?.pipelines || []
  const roles = overview?.roles || []

  return (
    <div style={S.page}>
      <div style={S.between}>
        <div style={S.muted}>Pipelines of {project.name}.</div>
        <Button onClick={() => setEditing('new')} size="sm">
          <Codicon name="add" />
          New pipeline
        </Button>
      </div>
      {pipelines.length === 0 ? (
        <EmptyState description="A pipeline is an ordered list of roles. Tasks need one to start." title="No pipelines yet" />
      ) : null}
      {pipelines.map(p => (
        <div key={p.name} style={S.card}>
          <div style={S.between}>
            <span style={{ ...S.text, fontWeight: 600 }}>{p.name}</span>
            {p.error ? null : (
              <Button onClick={() => setEditing(p)} size="xs" variant="outline">
                Edit
              </Button>
            )}
          </div>
          {p.error ? <Problems message={p.error} /> : <StageChips stages={p.stages} />}
          {p.description ? <div style={S.muted}>{p.description}</div> : null}
        </div>
      ))}
      {editing ? <PipelineDialog initial={editing === 'new' ? null : editing} onClose={() => setEditing(null)} project={project} roles={roles} /> : null}
    </div>
  )
}
