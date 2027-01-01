import { memo, useMemo, useState } from 'react'
import { csv, direction, download, fill, format, isChange, isNumeric } from '../format'
import { useTick } from '../live'
import type { Block, Run } from '../types'
import { Badge } from './Misc'

type Col = { key: string; label: string; fmt: string; link?: string; url?: string; wrap?: boolean }
type Row = Record<string, any>

export function Spark({ data, width = 72, height = 16 }: { data: (number | null)[]; width?: number; height?: number }) {
  const ok = data.filter((x): x is number => x !== null)
  if (ok.length < 2) return <span className="muted">–</span>
  const lo = Math.min(...ok), hi = Math.max(...ok)
  const pts = data.map((v, i) => (v === null ? null : `${((i / (data.length - 1)) * width).toFixed(1)},${(height - 2 - ((v - lo) / (hi - lo || 1)) * (height - 4)).toFixed(1)}`)).filter(Boolean)
  return (
    <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none" className="spark" role="img" aria-label={`Trend from ${format(ok[0], 'num')} to ${format(ok[ok.length - 1], 'num')}`}>
      <polyline points={pts.join(' ')} fill="none" className={ok[ok.length - 1] >= ok[0] ? 'up' : 'down'} />
    </svg>
  )
}

const Cell = memo(function Cell({ c, row, value, run }: { c: Col; row: Row; value: any; run: Run }) {
  const fmt = isNumeric(c.fmt) && row._fmt ? row._fmt : c.fmt
  if (c.fmt === 'spark') return <Spark data={Array.isArray(value) ? value : []} />
  if (c.fmt === 'bar' || c.fmt === 'bar100') {
    if (typeof value !== 'number') return null
    const share = Math.min(1, Math.abs(c.fmt === 'bar' ? value : value / 100))
    return <span className="bar" aria-hidden><i className={value < 0 ? 'neg' : ''} style={{ width: `${share * 100}%` }} /></span>
  }
  if (c.fmt === 'badge') return value ? <Badge text={String(value)} /> : null
  const text = format(value, fmt) + (row._marks?.[c.key] ?? '')
  const href = c.url ? row[c.url] : undefined
  if (typeof href === 'string' && /^https?:\/\//.test(href)) return <a href={href} target="_blank" rel="noopener noreferrer">{text}</a>
  if (c.link && value !== null && value !== '' && value !== undefined) {
    const command = fill(c.link, row)
    return <button className="link" title={command} onClick={(e) => run(command, e.ctrlKey || e.metaKey)}>{text}</button>
  }
  return <>{text}</>
})

function LiveRow({ id, columns, row, run }: { id: string; columns: Col[]; row: Row; run: Run }) {
  const t = useTick(id)
  const merged = t ? { ...row, last: t.last, chg: t.prev ? t.last - t.prev : row.chg, pct: t.prev ? t.last / t.prev - 1 : row.pct, src: t.source, date: t.t } : row
  return <RowView columns={columns} row={merged} run={run} live={t ? `${t.source}, ${format(t.t, 'datetime')}; change over 24 hours` : ''} flash={t?.last} />
}

function RowView({ columns, row, run, live, flash }: { columns: Col[]; row: Row; run: Run; live?: string; flash?: number }) {
  return (
    <tr title={row._tip || undefined}>
      {columns.map((c, i) => (
        <td key={i} className={[isNumeric(c.fmt) ? 'num' : '', isChange(c.fmt) ? direction(row[c.key]) : '', c.wrap ? 'wrap' : ''].join(' ')}>
          {live && c.key === 'last' ? <span key={flash} className="flash" title={`Live: ${live}`}><i className="dot" aria-label="live" /><Cell c={c} row={row} value={row[c.key]} run={run} /></span> : <Cell c={c} row={row} value={row[c.key]} run={run} />}
        </td>
      ))}
    </tr>
  )
}

export function Table({ block, run, live }: { block: Block; run: Run; live: string[] }) {
  const columns = block.columns as Col[]
  const rows = block.rows as Row[]
  const [sort, setSort] = useState<{ key: string; up: boolean } | null>(null)
  const sorted = useMemo(() => {
    if (!sort) return rows
    const missing = (v: any) => v === null || v === undefined || v === ''
    return [...rows].sort((a, b) => {
      const x = a[sort.key], y = b[sort.key]
      if (missing(x) || missing(y)) return missing(x) ? (missing(y) ? 0 : 1) : -1 // blanks always last
      return (typeof x === 'number' && typeof y === 'number' ? x - y : String(x).localeCompare(String(y))) * (sort.up ? 1 : -1)
    })
  }, [rows, sort])
  const liveId = (r: Row) => (columns.some((c) => c.key === 'last') ? live.find((i) => i.split(':')[1] === r.symbol) : undefined)
  return (
    <section className="block">
      <header>
        <h3>{block.title}</h3>
        <button className="tool" title="Download this table as CSV" onClick={() => download('aperture-table.csv', csv(columns.filter((c) => c.label && !['spark', 'bar', 'bar100'].includes(c.fmt)), sorted))}>CSV</button>
      </header>
      <div className="scroll">
        <table className={block.compact ? 'compact' : ''}>
          <thead>
            <tr>
              {columns.map((c, i) => (
                <th key={i} className={isNumeric(c.fmt) ? 'num' : ''} aria-sort={sort?.key === c.key ? (sort.up ? 'ascending' : 'descending') : undefined}>
                  {c.label && c.fmt !== 'spark' && !c.fmt.startsWith('bar') ? (
                    <button onClick={() => setSort((s) => (s?.key === c.key ? (s.up ? null : { key: c.key, up: true }) : { key: c.key, up: !isNumeric(c.fmt) }))}>{c.label}{sort?.key === c.key ? (sort.up ? ' ▲' : ' ▼') : ''}</button>
                  ) : c.label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {sorted.map((r, i) => {
              const id = liveId(r)
              return id ? <LiveRow key={id} id={id} columns={columns} row={r} run={run} /> : <RowView key={i} columns={columns} row={r} run={run} />
            })}
          </tbody>
        </table>
        {!rows.length && <p className="muted pad">No rows.</p>}
      </div>
    </section>
  )
}
