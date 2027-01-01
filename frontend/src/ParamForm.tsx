import { useEffect, useState } from 'react'
import type { Fn } from './types'

const show = (v: unknown) => (v === null || v === undefined ? '' : Array.isArray(v) ? v.join(' ') : String(v))

/** Editable inputs generated from the function's declared parameters. */
export function ParamForm({ fn, values, submit }: { fn: Fn; values: Record<string, unknown>; submit: (p: Record<string, unknown>) => void }) {
  const start = () => Object.fromEntries(fn.params.map((p) => [p.name, show(values[p.name])]))
  const [form, setForm] = useState<Record<string, string>>(start)
  const [more, setMore] = useState(false)
  const stamp = JSON.stringify(values)
  useEffect(() => setForm(start()), [fn.code, stamp]) // eslint-disable-line react-hooks/exhaustive-deps

  const send = (f: Record<string, string>) => {
    // A cleared field means "use the default", so it is left out.
    submit(Object.fromEntries(Object.entries(f).filter(([, v]) => v.trim() !== '')))
  }
  const params = fn.params.filter((p) => !(p.kind === 'symbol'))
  if (!params.length) return null
  const shown = params.filter((p) => more || !p.advanced)
  const auto = !fn.mutates
  return (
    <form className="params" onSubmit={(e) => { e.preventDefault(); send(form) }}>
      {shown.map((p) => (
        <label key={p.name} className={p.kind === 'text' ? 'wide' : ''}>
          <span>{p.label}</span>
          {p.kind === 'choice' ? (
            <select value={form[p.name] ?? ''} onChange={(e) => { const f = { ...form, [p.name]: e.target.value }; setForm(f); if (auto) send(f) }}>
              {p.choices.map((c) => <option key={c} value={c}>{c || 'any'}</option>)}
            </select>
          ) : p.kind === 'text' ? (
            <textarea rows={2} value={form[p.name] ?? ''} onChange={(e) => setForm({ ...form, [p.name]: e.target.value })} />
          ) : (
            <input
              value={form[p.name] ?? ''} type={p.kind === 'date' ? 'date' : 'text'} inputMode={p.kind === 'int' || p.kind === 'float' ? 'decimal' : undefined}
              size={p.kind === 'int' || p.kind === 'float' ? 6 : p.kind === 'symbols' ? 22 : 12} spellCheck={false} placeholder={p.default === null ? '' : show(p.default)}
              onChange={(e) => setForm({ ...form, [p.name]: e.target.value })}
            />
          )}
        </label>
      ))}
      <button type="submit">Run</button>
      {params.some((p) => p.advanced) && <button type="button" className="quiet" onClick={() => setMore(!more)}>{more ? 'Simple' : 'Advanced'}</button>}
    </form>
  )
}
