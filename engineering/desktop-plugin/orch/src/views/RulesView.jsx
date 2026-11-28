// Rules tab: the project's standing rules (policy). Saved with POST /policy.

import { Button, ErrorState, Input, Switch, useQuery } from '@hermes/plugin-sdk'
import { useEffect, useState } from 'react'

import { getPolicy, savePolicy } from '../api.js'
import { formToPolicy, policyProblems, policyToForm } from '../logic.js'
import { errorText, Field, ListEditor, Problems, QK, S, useAction } from './common.jsx'

export function RulesView({ project }) {
  const q = useQuery({ queryKey: [QK, 'policy', project.slug], queryFn: () => getPolicy(project.slug) })
  const [form, setForm] = useState(null)
  const [saved, setSaved] = useState(false)
  const act = useAction()

  useEffect(() => {
    setForm(null)
  }, [project.slug])

  useEffect(() => {
    if (q.data && form === null) setForm(policyToForm(q.data))
  }, [q.data, form])

  if (q.isError) return <ErrorState description={errorText(q.error)} title="Could not load the rules" />
  if (!form) return <div style={S.page}><div style={S.faint}>Loading…</div></div>

  const set = patch => {
    setSaved(false)
    setForm(f => ({ ...f, ...patch }))
  }
  const local = policyProblems(form)

  const save = async () => {
    const r = await act.run(() => savePolicy(project.slug, formToPolicy(form)))
    if (r.ok) {
      setForm(policyToForm(r.value))
      setSaved(true)
    }
  }

  return (
    <div style={{ ...S.page, maxWidth: '40rem' }}>
      <div style={S.muted}>
        Standing rules for {project.name}. A task that breaks them cannot be accepted. Saved values are shown as the rules currently in force.
      </div>
      <Field hint="Glob patterns, e.g. secrets/* or *.pem." label="Forbidden paths">
        <ListEditor addLabel="Add path" disabled={act.busy} items={form.forbid_paths} mono onChange={v => set({ forbid_paths: v })} placeholder="path/or/glob" />
      </Field>
      <div style={S.between}>
        <div style={S.colTight}>
          <div style={S.label}>Block manifest version change</div>
          <div style={S.faint}>Refuse tasks that change the version in the project manifest.</div>
        </div>
        <Switch checked={form.forbid_manifest_version_change} disabled={act.busy} onCheckedChange={v => set({ forbid_manifest_version_change: v === true })} />
      </div>
      <Field hint="Tasks may never be committed to these branches." label="Protected branches">
        <ListEditor addLabel="Add branch" disabled={act.busy} items={form.protected_branches} mono onChange={v => set({ protected_branches: v })} placeholder="main" />
      </Field>
      <Field hint="Leave empty for no limit." label="Max changed files">
        <Input disabled={act.busy} inputMode="numeric" onChange={e => set({ max_changed_files: e.target.value })} style={{ maxWidth: '10rem' }} value={form.max_changed_files} />
      </Field>
      {local.length ? <Problems message="" problems={local} /> : null}
      <Problems message={act.error} problems={act.problems} />
      <div style={S.row}>
        <Button disabled={act.busy || local.length > 0} onClick={save}>
          {act.busy ? 'Saving…' : 'Save rules'}
        </Button>
        {saved ? <span style={{ ...S.muted, color: 'var(--ui-green)' }}>Saved.</span> : null}
      </div>
    </div>
  )
}
