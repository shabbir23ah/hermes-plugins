// Settings tab: notifications + backend health.

import { Badge, Button, Checkbox, Input, Select, SelectContent, SelectItem, SelectTrigger, SelectValue, Switch, useQuery } from '@hermes/plugin-sdk'
import { useEffect, useState } from 'react'

import { getNotify, getSettings, saveNotify, saveSettings } from '../api.js'
import { formToLimit, limitToForm, NOTIFY_EVENTS, parseApiError } from '../logic.js'
import { errorText, Field, Problems, QK, S, useAction } from './common.jsx'
import { useRoles } from './TeamView.jsx'

const EVENT_LABEL = {
  review: 'A task is ready for review',
  done: 'A task is done',
  blocked: 'A task is blocked',
  question: 'A worker has a question for you',
  resumed: 'Hermes resumed a blocked task'
}

function Row({ title, hint, children }) {
  return (
    <div style={S.between}>
      <div style={S.colTight}>
        <div style={S.label}>{title}</div>
        {hint ? <div style={S.faint}>{hint}</div> : null}
      </div>
      {children}
    </div>
  )
}

function Health({ overview }) {
  const roles = useRoles()
  const parsed = roles.isError ? parseApiError(roles.error) : null
  const list = (roles.data || []).filter(r => !r.error)
  const pipelines = (overview?.pipelines || []).filter(p => !p.error)

  return (
    <div style={S.colTight}>
      <div style={S.section}>Health</div>
      {roles.isPending ? <div style={S.faint}>Checking…</div> : null}
      {parsed?.notInstalled ? (
        <>
          <div style={S.row}>
            <Badge variant="destructive">orch backend not installed</Badge>
          </div>
          <Problems message={parsed.message} />
        </>
      ) : null}
      {parsed && !parsed.notInstalled ? (
        <>
          <Badge variant="destructive">backend not reachable</Badge>
          <Problems message={errorText(roles.error)} />
        </>
      ) : null}
      {roles.data ? (
        <div style={S.rowWrap}>
          <Badge variant="success">backend reachable</Badge>
          <span style={S.muted}>{list.length} active roles</span>
          <span style={S.muted}>· {pipelines.length} pipelines in this project</span>
        </div>
      ) : null}
    </div>
  )
}

function CtoSettings() {
  const q = useQuery({ queryKey: [QK, 'settings'], queryFn: getSettings })
  const [form, setForm] = useState(null)
  const [saved, setSaved] = useState(false)
  const [invalid, setInvalid] = useState('')
  const act = useAction()

  useEffect(() => {
    if (q.data && form === null) setForm(limitToForm(q.data.cto_resume_limit))
  }, [q.data, form])

  const set = patch => {
    setSaved(false)
    setInvalid('')
    setForm(f => ({ ...f, ...patch }))
  }

  const save = async () => {
    const parsed = formToLimit(form)
    if (!parsed.ok) {
      setInvalid(parsed.error)
      return
    }
    setInvalid('')
    const r = await act.run(() => saveSettings({ cto_resume_limit: parsed.value }))
    if (r.ok) {
      setForm(limitToForm(r.value.cto_resume_limit))
      setSaved(true)
    }
  }

  return (
    <div style={S.colTight}>
      <div style={S.section}>Hermes as CTO</div>
      {q.isError ? <Problems message={errorText(q.error)} /> : null}
      {form ? (
        <div style={S.col}>
          <Field label="Hermes may resume a blocked task">
            <Select disabled={act.busy} onValueChange={v => set({ mode: v })} value={form.mode}>
              <SelectTrigger aria-label="Hermes resume mode" style={{ maxWidth: '16rem' }}>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="limit">Up to a limit</SelectItem>
                <SelectItem value="unlimited">No limit</SelectItem>
              </SelectContent>
            </Select>
          </Field>
          {form.mode === 'limit' ? (
            <Field hint="Each resume gives the worker 3 fresh tries. Your own Resume resets Hermes's count. 0 = only you can resume.">
              <div style={S.row}>
                <Input aria-label="Resume limit" disabled={act.busy} inputMode="numeric" onChange={e => set({ n: e.target.value })} style={{ width: '6rem' }} value={form.n} />
                <span style={S.text}>times per task</span>
              </div>
            </Field>
          ) : (
            <div style={S.faint}>Hermes can keep resuming a failing task; watch the Resumed notifications.</div>
          )}
          <Problems message={invalid || act.error} problems={invalid ? undefined : act.problems} />
          <div style={S.row}>
            <Button disabled={act.busy} onClick={save}>
              {act.busy ? 'Saving…' : 'Save'}
            </Button>
            {saved ? <span style={{ ...S.muted, color: 'var(--ui-green)' }}>Saved.</span> : null}
          </div>
        </div>
      ) : q.isPending ? (
        <div style={S.faint}>Loading…</div>
      ) : null}
    </div>
  )
}

export function SettingsView({ overview }) {
  const q = useQuery({ queryKey: [QK, 'notify'], queryFn: getNotify })
  const [cfg, setCfg] = useState(null)
  const [saved, setSaved] = useState(false)
  const act = useAction()

  useEffect(() => {
    if (q.data && cfg === null) setCfg({ ...q.data, events: [...(q.data.events || [])] })
  }, [q.data, cfg])

  const set = patch => {
    setSaved(false)
    setCfg(c => ({ ...c, ...patch }))
  }

  const save = async () => {
    const r = await act.run(() =>
      saveNotify({ macos: cfg.macos, hermes: cfg.hermes, hermes_target: (cfg.hermes_target || '').trim() || 'telegram', events: cfg.events })
    )
    if (r.ok) {
      setCfg({ ...r.value, events: [...(r.value.events || [])] })
      setSaved(true)
    }
  }

  return (
    <div style={{ ...S.page, maxWidth: '40rem' }}>
      <div style={S.colTight}>
        <div style={S.section}>Notifications</div>
        {q.isError ? <Problems message={errorText(q.error)} /> : null}
        {cfg ? (
          <div style={S.col}>
            <Row hint="A banner on this Mac when something needs you." title="macOS notifications">
              <Switch checked={cfg.macos === true} disabled={act.busy} onCheckedChange={v => set({ macos: v === true })} />
            </Row>
            <Row hint="Hermes sends the message to your messaging platform." title="Telegram via Hermes">
              <Switch checked={cfg.hermes === true} disabled={act.busy} onCheckedChange={v => set({ hermes: v === true })} />
            </Row>
            <Field hint="Where Hermes sends it. Default: telegram." label="Telegram target">
              <Input disabled={act.busy || cfg.hermes !== true} onChange={e => set({ hermes_target: e.target.value })} placeholder="telegram" style={{ maxWidth: '16rem' }} value={cfg.hermes_target || ''} />
            </Field>
            <Field label="Notify me when">
              <div style={S.colTight}>
                {NOTIFY_EVENTS.map(ev => (
                  <label key={ev} style={{ ...S.row, ...S.text }}>
                    <Checkbox
                      checked={cfg.events.includes(ev)}
                      disabled={act.busy}
                      onCheckedChange={on => set({ events: on === true ? [...cfg.events.filter(x => x !== ev), ev] : cfg.events.filter(x => x !== ev) })}
                    />
                    {EVENT_LABEL[ev]}
                  </label>
                ))}
              </div>
            </Field>
            <Problems message={act.error} problems={act.problems} />
            <div style={S.row}>
              <Button disabled={act.busy} onClick={save}>
                {act.busy ? 'Saving…' : 'Save'}
              </Button>
              {saved ? <span style={{ ...S.muted, color: 'var(--ui-green)' }}>Saved.</span> : null}
            </div>
            <div style={S.faint}>Desktop also shows a native alert when you are away from Hermes and a task needs you.</div>
          </div>
        ) : q.isPending ? (
          <div style={S.faint}>Loading…</div>
        ) : null}
      </div>
      <CtoSettings />
      <Health overview={overview} />
    </div>
  )
}
