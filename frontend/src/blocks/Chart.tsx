import {
  AreaSeries, CandlestickSeries, createChart, HistogramSeries, LineSeries, LineStyle, PriceScaleMode, type ISeriesApi, type SeriesType, type UTCTimestamp,
} from 'lightweight-charts'
import { useEffect, useRef, useState } from 'react'
import { autoDigits, day, download, fixed, format, stamp } from '../format'
import type { Block } from '../types'
import { color, DOWN, GRID, MUTED, SURFACE, UP } from './palette'

type Series = { name: string; kind: string; data: number[][]; dashed?: boolean }
const lastOf = (s: Series) => s.data[s.data.length - 1]

/** Time chart with a crosshair legend. Every series shares one axis. */
export function Chart({ block }: { block: Block }) {
  const host = useRef<HTMLDivElement>(null)
  const [at, setAt] = useState<{ time: number; values: (number[] | undefined)[] } | null>(null)
  const [asTable, setAsTable] = useState(false)
  const chartRef = useRef<ReturnType<typeof createChart>>(null)
  const series = (block.series as Series[]).filter((s) => s.data.length)
  const names = series.filter((s) => s.kind !== 'candles').map((s) => s.name)
  const when = block.intraday ? stamp : day
  const main = block.mountain ? series[0] : undefined // drawn as a white line over a blue fill
  const tone = (s: Series) => (s === main ? '#ffffff' : color(names.indexOf(s.name) + (main?.kind === 'candles' ? 1 : 0)))

  useEffect(() => {
    if (asTable || !host.current || !series.length) return
    const candles = series.some((s) => s.kind === 'candles')
    const chart = createChart(host.current, {
      autoSize: true,
      layout: { background: { color: SURFACE }, textColor: MUTED, fontFamily: "'IBM Plex Sans Condensed', sans-serif", fontSize: 12, attributionLogo: block.height >= 200 },
      grid: { vertLines: { color: GRID, style: LineStyle.Dotted }, horzLines: { color: GRID, style: LineStyle.Dotted } },
      rightPriceScale: { borderColor: GRID, mode: block.log ? PriceScaleMode.Logarithmic : PriceScaleMode.Normal, scaleMargins: { top: 0.12, bottom: 0.06 } },
      timeScale: { borderColor: GRID, minBarSpacing: 0.02, timeVisible: !!block.intraday },
      handleScroll: { vertTouchDrag: false }, // a finger moving up or down scrolls the page
      crosshair: { mode: 0, vertLine: { color: MUTED, labelBackgroundColor: '#5a3a0a' }, horzLine: { color: MUTED, labelBackgroundColor: '#5a3a0a' } },
      localization: { priceFormatter: (x: number) => (Math.abs(x) >= 1e6 ? format(x, 'big') : fixed(x, autoDigits(x))), timeFormatter: (t: number) => when(t * 1000) },
    })
    chartRef.current = chart
    const made: ISeriesApi<SeriesType>[] = series.map((s) => {
      const c = tone(s)
      const quiet = { priceLineVisible: false, lastValueVisible: series.length < 5 }
      if (s === main) {
        const a = chart.addSeries(AreaSeries, { lineColor: '#ffffff', topColor: '#1d5fc4cc', bottomColor: '#0b2a5c66', lineWidth: 1, ...quiet })
        a.setData(s.data.map((d) => ({ time: d[0] as UTCTimestamp, value: d[d.length - 1] })))
        return a
      }
      if (s.kind === 'candles') {
        const a = chart.addSeries(CandlestickSeries, { upColor: UP, downColor: DOWN, wickUpColor: UP, wickDownColor: DOWN, borderVisible: false, ...quiet })
        a.setData(s.data.map((d) => ({ time: d[0] as UTCTimestamp, open: d[1], high: d[2], low: d[3], close: d[4] })))
        return a
      }
      const data = s.data.map((d) => ({ time: d[0] as UTCTimestamp, value: d[1] }))
      const a: ISeriesApi<SeriesType> = s.kind === 'histogram' ? chart.addSeries(HistogramSeries, { color: c, ...quiet })
        : s.kind === 'area' ? chart.addSeries(AreaSeries, { lineColor: c, topColor: c + '40', bottomColor: c + '05', lineWidth: 2, ...quiet })
          : chart.addSeries(LineSeries, { color: c, lineWidth: candles ? 1 : 2, lineStyle: s.dashed ? LineStyle.Dashed : LineStyle.Solid, ...quiet })
      a.setData(data)
      return a
    })
    for (const l of block.levels ?? []) made[0].createPriceLine({ price: l.price, color: MUTED, lineWidth: 1, lineStyle: LineStyle.Dotted, title: l.label, axisLabelVisible: true })
    for (const b of block.bands ?? []) made[0].createPriceLine({ price: b, color: MUTED, lineWidth: 1, lineStyle: LineStyle.Dotted, title: '', axisLabelVisible: false })
    chart.timeScale().fitContent()
    chart.subscribeCrosshairMove((p) => {
      if (!p.time) return setAt(null)
      setAt({ time: p.time as number, values: made.map((m) => { const d: any = p.seriesData.get(m); return d ? ('value' in d ? [d.value] : [d.open, d.high, d.low, d.close]) : undefined }) })
    })
    return () => { chartRef.current = null; chart.remove() }
  }, [block, asTable]) // eslint-disable-line react-hooks/exhaustive-deps

  if (!series.length) return <section className="block"><header><h3>{block.title}</h3></header><p className="muted pad">No observations.</p></section>
  const shot = () => chartRef.current?.takeScreenshot().toBlob((b) => b && download('aperture-chart.png', b))
  return (
    <section className="block chart">
      <header>
        <h3>{block.title}</h3>
        <button className="tool" onClick={() => setAsTable(!asTable)}>{asTable ? 'Chart' : 'Table'}</button>
        {!asTable && <button className="tool" title="Save as PNG" onClick={shot}>PNG</button>}
      </header>
      {asTable ? <SeriesTable series={series} when={when} /> : (
        <>
          {main && !at ? <Summary s={main} when={day} others={series.slice(1).map((s) => [s.name, lastOf(s)[1], tone(s)])} /> : <div className="legend">
            <span className="muted">{at ? when(at.time * 1000) : `to ${when(Math.max(...series.map((s) => lastOf(s)[0])) * 1000)}`}</span>
            {series.map((s, i) => {
              const v = at ? at.values[i] : lastOf(s).slice(1)
              return (
                <span key={i}>
                  {s.kind !== 'candles' && <i style={{ background: tone(s) }} />}{s.name}{' '}
                  <b>{!v ? '–' : v.length === 4 ? v.map((x, k) => `${'OHLC'[k]} ${format(x, 'num')}`).join('  ') : format(v[0], Math.abs(v[0]) >= 1e6 ? 'big' : 'num')}</b>
                </span>
              )
            })}
          </div>}
          <div ref={host} style={{ height: `max(110px, min(${block.height}px, 100cqh - 48px))` }} role="img" aria-label={`${block.title || series[0].name}: time chart. Use the Table button for the values.`} />
        </>
      )}
    </section>
  )
}

/** Last, high, average and low of the line, over the period on screen. */
function Summary({ s, when, others }: { s: Series; when: (v: unknown) => string; others: [string, number, string][] }) {
  const close = s.data.map((d) => [d[0], d[d.length - 1]]), by = (f: (a: number, b: number) => boolean) => close.reduce((a, b) => (f(b[1], a[1]) ? b : a))
  const hi = by((a, b) => a > b), lo = by((a, b) => a < b)
  const lines: [string, number, string?][] = [['Last Price', close[close.length - 1][1], '#ffffff'], [`High on ${when(hi[0] * 1000)}`, hi[1]], ['Average', close.reduce((a, b) => a + b[1], 0) / close.length], [`Low on ${when(lo[0] * 1000)}`, lo[1]], ...others]
  return <dl className="summary">{lines.map(([k, v, c]) => <div key={k}><dt>{c && <i style={{ background: c }} />}{k}</dt><dd>{format(v, Math.abs(v) >= 1e6 ? 'big' : 'num')}</dd></div>)}</dl>
}

function SeriesTable({ series, when }: { series: Series[]; when: (v: unknown) => string }) {
  const times = [...new Set(series.flatMap((s) => s.data.map((d) => d[0])))].sort((a, b) => b - a).slice(0, 250)
  const maps = series.map((s) => new Map(s.data.map((d) => [d[0], d[d.length - 1]])))
  return (
    <div className="scroll tall">
      <table><thead><tr><th>Date</th>{series.map((s, i) => <th key={i} className="num">{s.name}</th>)}</tr></thead>
        <tbody>{times.map((t) => <tr key={t}><td>{when(t * 1000)}</td>{maps.map((m, i) => <td key={i} className="num">{format(m.get(t), 'num')}</td>)}</tr>)}</tbody>
      </table>
    </div>
  )
}
