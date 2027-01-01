import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react'
import { api } from './api'
import { BROWSER } from './backend'
import { download } from './format'
import { close, order, PRESETS, push, resize, restore, split, swap, type Workspace } from './layout'
import { connect, useAlerts, useStatus } from './live'
import { Panel } from './Panel'
import type { Meta } from './types'

const Boot = BROWSER ? lazy(() => import('./engine/ui').then((m) => ({ default: m.Boot }))) : null
const BrowserData = BROWSER ? lazy(() => import('./engine/ui').then((m) => ({ default: m.BrowserData }))) : null
const STORE = 'aperture.workspace'
const KEYS: [string, string, string][] = [
  ['F2', 'Equities', 'EQS'], ['F3', 'Rates', 'CRV'], ['F4', 'Currencies', 'FXC'], ['F6', 'Commodities', 'ENRG'],
  ['F7', 'Crypto', 'CSCR'], ['F8', 'News', 'N'], ['F9', 'Sentiment', 'FNG'],
]

function initial(): Workspace {
  try {
    const saved = restore(JSON.parse(localStorage.getItem(STORE) ?? 'null'))
    if (saved) return saved
  } catch { /* unreadable saved state: start fresh */ }
  return PRESETS.Overview()
}

export function App() {
  const [meta, setMeta] = useState<Meta | null>(null)
  const [failed, setFailed] = useState('')
  const [w, setW] = useState<Workspace>(initial)
  const [max, setMax] = useState(false)
  const [saved, setSaved] = useState<Record<string, unknown>>({})
  const [recall, setRecall] = useState<string[]>([])
  const grid = useRef<HTMLDivElement>(null)
  const status = useStatus()
  const [alerts, clearAlerts] = useAlerts()
  const ids = order(w.layout)

  const load = useCallback(() => {
    setFailed('')
    api.meta().then(setMeta, (e) => { setFailed(e.message); if (!BROWSER) setTimeout(load, 3000) })
  }, [])
  useEffect(() => {
    load()
    connect()
    api.workspaces().then(setSaved, () => {})
  }, [load])
  useEffect(() => { localStorage.setItem(STORE, JSON.stringify(w)) }, [w])

  const run = useCallback((id: string, line: string, next = false) => {
    if (!line) return
    setRecall((r) => [line, ...r.filter((x) => x !== line)].slice(0, 100))
    setW((s) => {
      const all = order(s.layout)
      const target = next && all.length > 1 ? all[(all.indexOf(id) + 1) % all.length] : id
      const symbol = s.panels[id].history[s.panels[id].at].symbol
      return { ...s, active: target, panels: { ...s.panels, [target]: push(s.panels[target], { line, symbol }) } }
    })
  }, [])
  const step = useCallback((id: string, by: number) => setW((s) => {
    const p = s.panels[id]
    const at = Math.max(0, Math.min(p.history.length - 1, p.at + by))
    return at === p.at ? s : { ...s, panels: { ...s.panels, [id]: { ...p, at } } }
  }), [])
  /** A panel loaded a security: remember it, and let linked panels follow. */
  const onSymbol = useCallback((id: string, symbol: string) => setW((s) => {
    const p = s.panels[id]
    const now = p.history[p.at]
    if (now.symbol === symbol) return s
    now.symbol = symbol // the view on screen already shows it, so the entry must not run again
    const panels = { ...s.panels, [id]: { ...p } }
    if (p.linked) for (const [k, q] of Object.entries(s.panels)) {
      const e = q.history[q.at]
      const fn = k !== id && q.linked && meta?.functions.find((f) => f.needsSymbol && e.line.toUpperCase().split(/\s+/).includes(f.code))
      if (fn && e.symbol !== symbol) panels[k] = push(q, { line: `${symbol} ${fn.code}`, symbol })
    }
    return { ...s, panels }
  }), [meta])

  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      const typing = (e.target as HTMLElement).closest('input, textarea, select')
      const focus = () => document.querySelector<HTMLInputElement>('.panel.active .cmd input')?.focus()
      const market = KEYS.find(([k]) => k === e.key)
      if ((e.ctrlKey && e.key.toLowerCase() === 'k') || (e.key === '/' && !typing)) { e.preventDefault(); focus() }
      else if (market && !e.ctrlKey && !e.altKey) { e.preventDefault(); run(w.active, market[2]) }
      else if (e.altKey && /^[1-8]$/.test(e.key)) { e.preventDefault(); const id = ids[+e.key - 1]; if (id) { setW((s) => ({ ...s, active: id })) } }
      else if (e.altKey && e.key === 'ArrowLeft') { e.preventDefault(); step(w.active, -1) }
      else if (e.altKey && e.key === 'ArrowRight') { e.preventDefault(); step(w.active, 1) }
      else if (e.altKey && e.key.toLowerCase() === 'm') { e.preventDefault(); setMax((m) => !m) }
    }
    addEventListener('keydown', key)
    return () => removeEventListener('keydown', key)
  })

  const drag = (e: React.PointerEvent, way: 'x' | 'y', col: number, row = 0) => {
    e.preventDefault()
    const box = grid.current!.getBoundingClientRect()
    let last = way === 'x' ? e.clientX : e.clientY
    const move = (m: PointerEvent) => {
      const now = way === 'x' ? m.clientX : m.clientY
      const d = (now - last) / (way === 'x' ? box.width : box.height)
      last = now
      setW((s) => ({ ...s, layout: way === 'x' ? resize(s.layout, col, d) : s.layout.map((c, i) => (i === col ? { ...c, rows: resize(c.rows, row, d) } : c)) }))
    }
    const stop = () => { removeEventListener('pointermove', move); removeEventListener('pointerup', stop) }
    addEventListener('pointermove', move)
    addEventListener('pointerup', stop)
  }
  const nudge = (e: React.KeyboardEvent, way: 'x' | 'y', col: number, row = 0) => {
    const d = { ArrowLeft: -0.02, ArrowUp: -0.02, ArrowRight: 0.02, ArrowDown: 0.02 }[e.key]
    if (!d || e.altKey) return
    e.preventDefault()
    setW((s) => ({ ...s, layout: way === 'x' ? resize(s.layout, col, d) : s.layout.map((c, i) => (i === col ? { ...c, rows: resize(c.rows, row, d) } : c)) }))
  }

  /** One document covering every open panel that does not change stored data. */
  const reportAll = async () => {
    const sections = []
    for (const id of ids) {
      const p = w.panels[id]
      const e = p.history[p.at]
      const c = await api.parse(e.line || 'HOME', e.symbol).catch(() => null)
      if (c && !meta?.functions.find((f) => f.code === c.code)?.mutates) sections.push({ code: c.code, params: c.params, line: `${e.symbol && !e.line.toUpperCase().includes(e.symbol) ? `${e.symbol} ` : ''}${e.line || 'HOME'}` })
    }
    const title = prompt('Report title', 'Research report')
    if (title) await api.report(title, sections).then((b) => download('aperture-report.html', b), (e) => alert(e.message))
  }
  const pickWorkspace = async (value: string) => {
    if (value === '+report') return void reportAll()
    if (value === '+save') {
      const name = prompt('Name this workspace')?.trim().slice(0, 40)
      if (!name) return
      await api.saveWorkspace(name, w)
      setSaved(await api.workspaces())
    } else if (value.startsWith('-')) {
      if (!confirm(`Delete workspace ${value.slice(1)}?`)) return
      await api.deleteWorkspace(value.slice(1))
      setSaved(await api.workspaces())
    } else {
      const next = value.startsWith('=') ? restore(structuredClone(saved[value.slice(1)])) : PRESETS[value]?.()
      if (next) { setW(next); setMax(false) }
    }
  }

  if (!meta && Boot) return <Suspense><Boot /></Suspense>
  if (!meta) return <main className="boot"><p>{failed || 'Starting the terminal'}</p>{failed && <p className="muted">Trying again every three seconds.</p>}</main>
  const cell = (id: string) => (
    <Panel
      key={id} id={id} number={ids.indexOf(id) + 1} state={w.panels[id]} active={w.active === id} maximised={max} meta={meta} recall={recall}
      run={(line, next) => run(id, line, next)} step={(by) => step(id, by)} focus={() => w.active !== id && setW((s) => ({ ...s, active: id }))} onSymbol={(s) => onSymbol(id, s)}
      toggleLink={() => setW((s) => ({ ...s, panels: { ...s.panels, [id]: { ...s.panels[id], linked: !s.panels[id].linked } } }))}
      maximise={() => { setW((s) => ({ ...s, active: id })); setMax(!max) }} close={() => { setMax(false); setW((s) => close(s, id)) }}
      split={(way) => { setMax(false); setW((s) => split(s, id, way, 'HOME', s.panels[id].history[s.panels[id].at].symbol)) }} onDrop={(from) => setW((s) => swap(s, from, id))}
    />
  )
  return (
    <>
      <nav className="top">
        <strong><svg viewBox="0 0 32 32" width="15" height="15" aria-hidden><path d="M16 5a11 11 0 1 0 11 11" fill="none" stroke="currentColor" strokeWidth="4" /><circle cx="16" cy="16" r="4.5" fill="currentColor" /></svg>APERTURE</strong>
        {KEYS.map(([k, name, code]) => <button key={k} onClick={() => run(w.active, code)}><kbd>{k}</kbd>{name}</button>)}
        <span className="spacer" />
        <select aria-label="Workspace" value="" onChange={(e) => void pickWorkspace(e.target.value)}>
          <option value="" disabled>Workspaces</option>
          <optgroup label="Presets">{Object.keys(PRESETS).map((k) => <option key={k}>{k}</option>)}</optgroup>
          {Object.keys(saved).length > 0 && <optgroup label="Saved">{Object.keys(saved).map((k) => <option key={k} value={`=${k}`}>{k}</option>)}</optgroup>}
          <option value="+save">Save current as…</option>
          <option value="+report">Build report from open panels</option>
          {Object.keys(saved).length > 0 && <optgroup label="Delete">{Object.keys(saved).map((k) => <option key={k} value={`-${k}`}>Delete {k}</option>)}</optgroup>}
        </select>
        {BrowserData && <Suspense><BrowserData /></Suspense>}
        <button onClick={() => run(w.active, 'HELP')}>Help</button>
        <span className={`stream ${status.status}`} title="Live crypto stream; other markets update on request"><i />{status.status === 'streaming' ? `Live ${status.feed}` : status.status === 'offline' ? 'Engine offline' : status.status === 'idle' ? 'Stream idle' : `Stream ${status.status}`}</span>
        <Clock />
      </nav>
      {alerts.length > 0 && <div className="alerts" role="alert">{alerts.map((a, i) => <p key={i}>{a}</p>)}<button onClick={clearAlerts}>Dismiss</button></div>}
      <main className={`grid ${max ? 'max' : ''}`} ref={grid}>
        {w.layout.map((c, i) => (
          <div key={c.rows[0].id} className={`col ${max && !c.rows.some((r) => r.id === w.active) ? 'hidden' : ''} ${c.rows.some((r) => r.id === w.active) ? 'has-active' : ''}`} style={{ flexGrow: c.size }}>
            {c.rows.map((r, j) => (
              <div key={r.id} className={`cell ${max && r.id !== w.active ? 'hidden' : ''} ${r.id === w.active ? 'is-active' : ''}`} style={{ flexGrow: r.size }}>
                {cell(r.id)}
                {j < c.rows.length - 1 && <div className="sash y" role="separator" aria-orientation="horizontal" tabIndex={0} aria-label="Resize rows" onPointerDown={(e) => drag(e, 'y', i, j)} onKeyDown={(e) => nudge(e, 'y', i, j)} />}
              </div>
            ))}
            {i < w.layout.length - 1 && <div className="sash x" role="separator" aria-orientation="vertical" tabIndex={0} aria-label="Resize columns" onPointerDown={(e) => drag(e, 'x', i)} onKeyDown={(e) => nudge(e, 'x', i)} />}
          </div>
        ))}
      </main>
      {ids.length > 1 && <nav className="switcher" aria-label="Panels">{ids.map((id, i) => <button key={id} aria-pressed={id === w.active} onClick={() => setW((s) => ({ ...s, active: id }))}>{i + 1}</button>)}</nav>}
    </>
  )
}

function Clock() {
  const [now, set] = useState(() => new Date())
  useEffect(() => { const t = setInterval(() => set(new Date()), 1000); return () => clearInterval(t) }, [])
  return <time title="Coordinated Universal Time">{now.toISOString().slice(11, 19)} UTC</time>
}
