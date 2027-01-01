/** Pieces every screen of the light edition uses. */
import { lazy, Suspense, useEffect, useState, useSyncExternalStore, type ReactNode } from 'react'
import { day, stamp } from '../format'
import type { Block, Prov, ViewData } from '../types'
import { current, watch } from './data'

const Blocks = lazy(() => import('../blocks').then((m) => ({ default: m.Blocks }))) // the charts load with the first detail
export const useFeed = () => useSyncExternalStore(watch, current)
export const WIDE = matchMedia('(min-width: 800px)'), LARGE = matchMedia('(min-width: 1000px) and (min-height: 640px)') // two panels, three panels
export const useMedia = (m: MediaQueryList) => useSyncExternalStore((f) => { m.addEventListener('change', f); return () => m.removeEventListener('change', f) }, () => m.matches)

/** Loads something, and says plainly when it cannot. */
export function useLoad<T>(key: string, job: () => Promise<T>) {
  const [s, set] = useState<{ key: string; data?: T; error?: string }>({ key })
  const [turn, retry] = useState(0)
  useEffect(() => {
    let on = true
    set({ key })
    job().then((data) => on && set({ key, data }), (e) => on && set({ key, error: e.message }))
    return () => { on = false }
  }, [key, turn]) // eslint-disable-line react-hooks/exhaustive-deps
  return { ...(s.key === key ? s : { key }), retry: () => retry(turn + 1) }
}
export function State({ error, retry }: { error?: string; retry: () => void }) {
  return error ? <div className="state" role="alert"><p>{error}</p><button className="button" onClick={retry}>Try again</button></div> : <p className="state muted" role="status">Loading</p>
}

/** The red bar of every screen: its function code, numbered actions, and the title at the right. */
export function Strip({ code, title, level = 1, children }: { code: string; title: string; level?: 1 | 2; children?: ReactNode }) {
  const H = level === 1 ? 'h1' : 'h2'
  return <div className="strip"><b>{code}</b>{children}<span className="spacer" /><H>{title}</H></div>
}
export function Chips<T extends string>({ all, value, set, label = 'Period' }: { all: readonly T[]; value: T; set: (v: T) => void; label?: string }) {
  return <div className="chips" role="group" aria-label={label}>{all.map((r) => <button key={r} aria-pressed={r === value} onClick={() => set(r)}>{r}</button>)}</div>
}
export const Draw = ({ blocks }: { blocks: Block[] }) => <Suspense fallback={<p className="state muted">Loading</p>}><div className="blocks"><Blocks blocks={blocks} live={[]} run={run} reload={() => {}} /></div></Suspense>

/** Warnings and sources of a finished view. */
export function Notes({ v }: { v: ViewData }) {
  const sources = [...new Map(v.provenance.map((p) => [p.provider + p.dataset, p])).values()]
  return (
    <div className="notes">
      {v.warnings.length > 0 && <ul>{v.warnings.map((w) => <li key={w}>{w}</li>)}</ul>}
      <details><summary>Sources</summary>{sources.map((p: Prov) => (
        <p key={p.provider + p.dataset}><a href={p.url} target="_blank" rel="noopener noreferrer">{p.name}: {p.dataset}</a><br />{p.observed_at && `Latest reading ${day(p.observed_at)}. `}Licence: {p.licence}.{p.attribution && ` ${p.attribution}.`}{p.note && ` ${p.note}.`}</p>))}
        <p>Calculated {stamp(v.generatedAt)}.</p></details>
    </div>
  )
}
export const PAGES: Record<string, [string, string]> = {
  CRV: ['US yield curve', 'Yields, slopes and recession signal'], MMKT: ['Money markets', 'SOFR and other overnight rates'],
  AUCT: ['Treasury auctions and debt', 'Recent results and total US debt'], COT: ['Futures positioning', 'What large traders hold'],
}
/** Runs the command behind a tile, a bar or a country, where the light edition has that screen. */
export function run(line: string) {
  const [a, b] = line.split(' ')
  location.hash = a === 'ECO' ? `#/economy/ECO.${b}` : b === 'FA' ? `#/companies/${a}` : `#/markets/${a}`
}
