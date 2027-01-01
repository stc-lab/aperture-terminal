import { Component, useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { api } from './api'
import { Blocks } from './blocks'
import { CommandLine } from './CommandLine'
import { download, format } from './format'
import type { PanelState } from './layout'
import { useSubscription } from './live'
import { ParamForm } from './ParamForm'
import type { Command, Fn, Meta, Prov, Run, ViewData } from './types'

/** Drops everything that would change stored data, leaving a command that only shows the current state. */
function viewOnly(c: Command, fn?: Fn): Command {
  if (!fn?.mutates) return c
  const keep = ['ALRT', 'NOTE'].includes(c.code) ? [] : fn.needsSymbol ? ['symbol'] : ['name']
  return { ...c, params: Object.fromEntries(Object.entries(c.params).filter(([k]) => keep.includes(k))) }
}

/** Writes form values back as a command line, so history, back and saved workspaces include them. */
export function toLine(fn: Fn, params: Record<string, unknown>): string {
  const same = (a: unknown, b: unknown) => String(a ?? '') === String(b ?? '')
  const quote = (v: string) => (/^[\w.,:@^-]+$/.test(v) ? v : `'${v.replaceAll("'", `'"'"'`)}'`)
  return [fn.code, ...fn.params.filter((p) => p.name in params && (p.kind === 'symbol' || !same(params[p.name], p.default))).map((p) => `${p.name}=${quote(String(params[p.name]))}`)].join(' ')
}

/** One broken block must not take down the other panels. */
class Boundary extends Component<{ children: ReactNode }, { error?: Error }> {
  state: { error?: Error } = {}
  static getDerivedStateFromError = (error: Error) => ({ error })
  render = () => (this.state.error ? <p className="error" role="alert">This view could not be drawn: {this.state.error.message}</p> : this.props.children)
}

type Props = {
  number: number; state: PanelState; active: boolean; maximised: boolean; meta: Meta; recall: string[]
  run: Run; step: (by: number) => void; focus: () => void; onSymbol: (s: string) => void
  toggleLink: () => void; maximise: () => void; close: () => void; split: (way: 'right' | 'down') => void; onDrop: (from: string) => void; id: string
}

export function Panel(p: Props) {
  const entry = p.state.history[p.state.at]
  const [view, setView] = useState<ViewData | null>(null)
  const [command, setCommand] = useState<Command | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [sources, setSources] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  const body = useRef<HTMLDivElement>(null)
  const abort = useRef<AbortController>(undefined)
  const restored = useRef(entry) // came with the saved layout, so it was run before
  const { onSymbol } = p

  const execute = useCallback(async (c: Command, quiet = false) => {
    abort.current?.abort()
    const mine = (abort.current = new AbortController())
    if (!quiet) { setBusy(true); setError('') }
    try {
      const v = await api.run(c, mine.signal)
      setCommand(c)
      setView(v)
      setError('')
      if (!quiet) body.current?.scrollTo(0, 0)
      if (v.symbol) onSymbol(v.symbol)
    } catch (e) {
      if (mine.signal.aborted) return
      if (quiet) return setError(`Refresh failed: ${(e as Error).message}`)
      setCommand(c)
      setView(null)
      setError((e as Error).message)
    } finally {
      if (abort.current === mine) setBusy(false)
    }
  }, [onSymbol])

  useEffect(() => {
    const line = entry.line || 'HOME'
    let dropped = false
    setBusy(true)
    api.parse(line, entry.symbol).then((c) => {
      if (dropped) return
      // Going back to, or reloading, a change such as "PORT add" must show the result, not repeat it.
      const fn = p.meta.functions.find((f) => f.code === c.code)
      if (restored.current === entry || entry.done) c = viewOnly(c, fn)
      entry.done = true
      return execute(c)
    }, (e) => { if (!dropped) { setView(null); setCommand(null); setBusy(false); setError(e.message) } })
    return () => { dropped = true }
  }, [entry]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => abort.current?.abort(), [])
  useEffect(() => { if (p.active) input.current?.focus({ preventScroll: true }) }, [p.active])

  const fn = p.meta.functions.find((f) => f.code === command?.code)
  useEffect(() => {
    if (!view?.refresh || !command) return
    const t = setInterval(() => document.visibilityState === 'visible' && execute(viewOnly(command, fn), true), view.refresh * 1000)
    return () => clearInterval(t)
  }, [view, command, fn, execute])
  useSubscription(view?.live ?? [])

  const menu = (view?.blocks ?? []).filter((b) => b.type === 'menu').flatMap((b) => b.items.map((i: any) => i.command as string))
  const exportReport = () => {
    if (!view || !fn) return
    api.report(view.title, [{ code: view.code, line: toLine(fn, view.params), params: view.params }]).then((b) => download(`aperture-${view.code.toLowerCase()}.html`, b), (e) => setError(e.message))
  }
  const exportView = () => view && download(`aperture-${view.code.toLowerCase()}.json`, JSON.stringify(view, null, 2), 'application/json')
  return (
    <section
      className={`panel ${p.active ? 'active' : ''}`} aria-label={`Panel ${p.number}: ${view?.title ?? entry.line}`} onMouseDownCapture={p.focus} onFocusCapture={p.focus}
      onDragOver={(e) => e.dataTransfer.types.includes('text/panel') && e.preventDefault()} onDrop={(e) => { const from = e.dataTransfer.getData('text/panel'); if (from) p.onDrop(from) }}
    >
      <CommandLine symbol={entry.symbol} line={entry.line} active={p.active} menu={menu} recall={p.recall} run={p.run} back={() => p.step(-1)} inputRef={input} />
      <div className="titlebar" draggable onDragStart={(e) => e.dataTransfer.setData('text/panel', p.id)} onDoubleClick={p.maximise}>
        <span className="number">{p.number}</span>
        <button onClick={() => p.step(-1)} disabled={p.state.at === 0} title="Back (Alt+Left)" aria-label="Back">‹</button>
        <button onClick={() => p.step(1)} disabled={p.state.at >= p.state.history.length - 1} title="Forward (Alt+Right)" aria-label="Forward">›</button>
        <button className="code" title={fn ? `${fn.summary}. Open help` : 'No function loaded'} onClick={() => fn && p.run(`HELP ${fn.code}`, true)}>{command?.code ?? ''}</button>
        <h2>{view?.title ?? fn?.title ?? entry.line}</h2>
        <span className="spacer" />
        <button onClick={p.toggleLink} aria-pressed={p.state.linked} className={p.state.linked ? 'on' : ''} title="Follow the security of other linked panels">Link</button>
        <button onClick={() => command && execute(viewOnly(command, fn))} title="Refresh">↻<span className="sr">Refresh</span></button>
        {!fn?.mutates && <button onClick={exportReport} title="Save a readable report with sources and the command that reproduces it">Report</button>}
        <button onClick={exportView} title="Save this view with its sources as JSON">Export</button>
        <button onClick={() => p.split('right')} title="New panel to the right" aria-label="New panel to the right">◫</button>
        <button onClick={() => p.split('down')} title="New panel below" aria-label="New panel below">⊟</button>
        <button onClick={p.maximise} title="Maximise (Alt+M)" aria-label={p.maximised ? 'Restore panel' : 'Maximise panel'}>{p.maximised ? '❐' : '□'}</button>
        <button onClick={p.close} title="Close panel" aria-label="Close panel">×</button>
      </div>
      {busy && <div className="progress" role="progressbar" aria-label="Loading" />}
      {fn && command && <ParamForm key={fn.code} fn={fn} values={view?.params ?? command.params} submit={(params) => {
        const symbol = view?.params.symbol ?? command.params.symbol
        const all = { ...(fn.needsSymbol && symbol ? { symbol } : {}), ...params }
        if (fn.mutates) void execute({ code: fn.code, params: all })
        else p.run(toLine(fn, all))
      }} />}
      <div className="body" ref={body} tabIndex={-1}>
        {error && <p className="error" role="alert">{error}{!view && fn && <><br /><button className="link" onClick={() => p.run(`HELP ${fn.code}`)}>Help on {fn.code}</button> <button className="link" onClick={() => p.run('HLTH')}>Provider health</button></>}</p>}
        {view && <Boundary key={view.generatedAt}><Blocks blocks={view.blocks} live={view.live} run={p.run} reload={() => command && execute(viewOnly(command, fn))} /></Boundary>}
        {view && view.warnings.length > 0 && <ul className="warnings">{view.warnings.map((w) => <li key={w}>{w}</li>)}</ul>}
        {sources && view && <Sources items={view.provenance} />}
      </div>
      <Footer view={view} open={sources} toggle={() => setSources(!sources)} />
    </section>
  )
}

function Footer({ view, open, toggle }: { view: ViewData | null; open: boolean; toggle: () => void }) {
  if (!view) return <footer />
  const names = [...new Set(view.provenance.map((x) => x.name))]
  const newest = view.provenance.map((x) => x.observed_at).filter(Boolean).sort().at(-1)
  return (
    <footer>
      {names.length ? <button onClick={toggle} aria-expanded={open}>Source: {names.slice(0, 2).join(', ')}{names.length > 2 ? ` +${names.length - 2}` : ''}</button> : <span>Calculated locally</span>}
      {newest && <span>Data to {format(newest, 'date')}</span>}
      {view.provenance.some((x) => /stale/i.test(x.freshness)) && <span className="warm">Stale data</span>}
      <span className="spacer" />
      <span>Built {format(view.generatedAt, 'datetime')}</span>
    </footer>
  )
}

function Sources({ items }: { items: Prov[] }) {
  return (
    <section className="block"><header><h3>Sources and licences</h3></header>
      <div className="scroll"><table><thead><tr><th>Provider</th><th>Dataset</th><th>Observed</th><th>Retrieved</th><th>Freshness</th><th>Licence</th><th>Note</th></tr></thead>
        <tbody>{items.map((s, i) => <tr key={i}><td title={s.attribution}>{s.name}</td><td>{/^https?:/.test(s.url) ? <a href={s.url} target="_blank" rel="noopener noreferrer">{s.dataset}</a> : s.dataset}</td><td>{format(s.observed_at, 'datetime')}</td><td>{format(s.retrieved_at, 'datetime')}</td><td>{s.freshness}</td><td className="wrap">{s.licence}</td><td className="wrap">{s.note}</td></tr>)}</tbody></table></div>
    </section>
  )
}
