// Shared bits for the Engineering views: styles (theme vars only), small components, action hook.

import { Button, Codicon, Input, relativeTime, useQueryClient } from '@hermes/plugin-sdk'
import { useCallback, useState } from 'react'

import { describeError } from '../api.js'
import { parseApiError } from '../logic.js'

export const QK = 'orch'

export const S = {
  col: { display: 'flex', flexDirection: 'column', gap: 12 },
  colTight: { display: 'flex', flexDirection: 'column', gap: 6 },
  row: { display: 'flex', alignItems: 'center', gap: 8 },
  rowWrap: { display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' },
  between: { display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 },
  page: { padding: 16, display: 'flex', flexDirection: 'column', gap: 16 },
  section: { fontSize: '0.7rem', fontWeight: 600, textTransform: 'uppercase', color: 'var(--ui-text-tertiary)' },
  muted: { fontSize: '0.7rem', color: 'var(--ui-text-tertiary)' },
  faint: { fontSize: '0.7rem', color: 'var(--ui-text-quaternary)' },
  label: { fontSize: '0.7rem', fontWeight: 500, color: 'var(--ui-text-secondary)' },
  text: { fontSize: '0.8rem', lineHeight: 1.4, overflowWrap: 'anywhere' },
  mono: { fontFamily: 'var(--font-mono, monospace)', fontSize: '0.7rem' },
  card: { border: '1px solid var(--ui-stroke-secondary)', borderRadius: 8, padding: '8px 10px', display: 'flex', flexDirection: 'column', gap: 6 },
  rowBtn: { display: 'block', width: '100%', textAlign: 'left', color: 'inherit' },
  error: { border: '1px solid var(--ui-red)', borderRadius: 6, padding: '6px 8px', fontSize: '0.75rem', color: 'var(--ui-red)', whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' },
  warn: { border: '1px solid var(--ui-yellow)', borderRadius: 6, padding: '6px 8px', fontSize: '0.75rem', color: 'var(--ui-yellow)', whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }
}

export const ago = seconds => (seconds ? relativeTime(seconds * 1000) : '')

export const errorText = err => describeError(err)

export function Field({ label, hint, children }) {
  return (
    <div style={S.colTight}>
      {label ? <div style={S.label}>{label}</div> : null}
      {children}
      {hint ? <div style={S.faint}>{hint}</div> : null}
    </div>
  )
}

/** Inline error / warning block; `problems` is a list shown in full. */
export function Problems({ message, problems, tone = 'error' }) {
  const list = Array.isArray(problems) ? problems.filter(Boolean) : []
  if (!message && list.length === 0) return null
  return (
    <div role={tone === 'error' ? 'alert' : 'status'} style={tone === 'error' ? S.error : S.warn}>
      {list.length === 0 ? message : null}
      {list.length > 0 ? (
        <>
          {message && tone === 'warn' ? <div>{message}</div> : null}
          {list.map((p, i) => (
            <div key={i}>• {p}</div>
          ))}
        </>
      ) : null}
    </div>
  )
}

export function Spinner({ label }) {
  return (
    <span style={{ ...S.row, gap: 6, color: 'var(--ui-text-secondary)', fontSize: '0.8rem' }}>
      <Codicon name="loading" spinning />
      {label}
    </span>
  )
}

/**
 * Run a mutation with a busy flag and an inline error; invalidates every orch query afterwards
 * so lists refresh. `run(fn)` resolves `{ok, value}`; it never throws.
 */
export function useAction() {
  const qc = useQueryClient()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [problems, setProblems] = useState([])

  const run = useCallback(
    async fn => {
      setBusy(true)
      setError('')
      setProblems([])
      try {
        const value = await fn()
        return { ok: true, value }
      } catch (e) {
        const p = parseApiError(e)
        setError(p.message)
        setProblems(p.problems)
        return { ok: false, error: e }
      } finally {
        setBusy(false)
        qc.invalidateQueries({ queryKey: [QK] })
      }
    },
    [qc]
  )

  const clear = useCallback(() => {
    setError('')
    setProblems([])
  }, [])

  return { run, busy, error, problems, clear }
}

/** Editable list of strings: one Input per row, remove button, "add" button. */
export function ListEditor({ items, onChange, placeholder, addLabel = 'Add', disabled, mono }) {
  const list = Array.isArray(items) ? items : []
  const set = (i, v) => onChange(list.map((x, n) => (n === i ? v : x)))
  return (
    <div style={S.colTight}>
      {list.map((item, i) => (
        <div key={i} style={S.row}>
          <Input
            disabled={disabled}
            onChange={e => set(i, e.target.value)}
            placeholder={placeholder}
            style={{ flex: 1, ...(mono ? S.mono : {}) }}
            value={item}
          />
          <Button
            aria-label="Remove"
            disabled={disabled}
            onClick={() => onChange(list.filter((_, n) => n !== i))}
            size="icon-xs"
            variant="ghost"
          >
            <Codicon name="close" />
          </Button>
        </div>
      ))}
      <div>
        <Button disabled={disabled} onClick={() => onChange([...list, ''])} size="xs" variant="outline">
          <Codicon name="add" />
          {addLabel}
        </Button>
      </div>
    </div>
  )
}

/** Colored diff text: + / - lines tinted with the theme diff tokens. */
export function DiffText({ text }) {
  const lines = String(text || '').split('\n')
  return (
    <>
      {lines.map((line, i) => {
        let color
        if (line.startsWith('+') && !line.startsWith('+++')) color = 'var(--ui-diff-add-foreground)'
        else if (line.startsWith('-') && !line.startsWith('---')) color = 'var(--ui-diff-remove-foreground)'
        return (
          <div key={i} style={color ? { color } : undefined}>
            {line || ' '}
          </div>
        )
      })}
    </>
  )
}

/** Reason string for a ConfirmDialog that needs the owner to type `expected` first. */
export function mustMatch(typed, expected) {
  if (typed.trim() !== expected) throw new Error(`Type ${expected} exactly to confirm.`)
}
