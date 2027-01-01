import { useState } from 'react'
import { api } from '../api'
import { direction, format, isChange } from '../format'
import { useTick } from '../live'
import type { Block, Run } from '../types'

const GOOD = /^(OK|PASS|STREAMING|INSTALLED|LOADED|APPROVED|ACTIVE ISSUED|CALM|BROAD|BULLISH TREND|RISK-ON|CLEAR|WATCHING|ON|AMPLE|SHALLOW)$/i
const BAD = /^(FAIL|DOWN|ERROR|STRESS|DEEP|NARROW|BEARISH TREND|RISK-OFF|TURBULENT|TRIGGERED|ACTIVE|STRAINED|CHANGED)$/i
const WARM = /^(DEGRADED|WARN|WARNING|STALE|HIGH|UNUSUAL MOVE|HIGH VOLATILITY|DATA|NEEDS KEY|NOT IN BROWSER|MISSING|NO DATA|NOT AVAILABLE|NOT INSTALLED|RECONNECTING|EXTREME .*)$/i
export function Badge({ text }: { text: string }) {
  return <span className={`badge ${GOOD.test(text) ? 'good' : BAD.test(text) ? 'bad' : WARM.test(text) ? 'warm' : ''}`}>{text.replaceAll('_', ' ')}</span>
}

export function KV({ block }: { block: Block }) {
  return (
    <section className="block">
      {block.title && <header><h3>{block.title}</h3></header>}
      <dl className="kv" style={{ '--cols': block.cols } as React.CSSProperties}>
        {block.items.map((i: any) => (
          <div key={i.k}>
            <dt>{i.k}</dt>
            <dd className={isChange(i.fmt) ? direction(i.v) : ''}>{i.fmt === 'badge' && i.v ? <Badge text={String(i.v)} /> : format(i.v, i.fmt)}</dd>
          </div>
        ))}
      </dl>
    </section>
  )
}

export function Quote({ block }: { block: Block }) {
  const t = useTick(block.id)
  const last = t?.last ?? block.last
  const prev = t?.prev
  const chg = prev ? last - prev : block.chg
  const pct = prev ? last / prev - 1 : block.pct
  return (
    <section className="block quote">
      <div className="price" key={last}>{format(last, 'num')}</div>
      <div className="unit">{block.unit}</div>
      <div className={direction(chg)}>{chg !== null && `${chg > 0 ? '▲' : chg < 0 ? '▼' : ''} ${format(chg, 'chg')}`}{pct !== null && pct !== undefined && `  ${format(pct, 'chgpct')}`}{prev ? ' 24h' : ''}</div>
      {(t?.bid ?? block.bid) != null && <div className="muted">Bid {format(t?.bid ?? block.bid, 'num')}  Ask {format(t?.ask ?? block.ask, 'num')}</div>}
      <div className="when"><Badge text={t ? 'STREAMING' : String(block.freshness).toUpperCase()} /> {format(t?.t ?? block.as_of, String(t?.t ?? block.as_of ?? '').endsWith('T00:00:00') ? 'date' : 'datetime')} · {t?.source ?? block.source}{block.note && !t && <span className="muted"> · {block.note}</span>}</div>
    </section>
  )
}

export function Gauge({ block }: { block: Block }) {
  const v = Math.max(0, Math.min(100, block.value))
  return (
    <section className="block gauge">
      <div><strong>{Math.round(block.value)}</strong><span>{block.label}</span><i className="muted">{block.title}</i></div>
      <div className="track" role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(v)} aria-label={block.label}>
        {block.bands.map((b: number) => <i key={b} style={{ left: `${b}%` }} />)}
        <b style={{ left: `${v}%` }} />
      </div>
      <div className="ends"><span>0 Extreme fear</span><span>50 Neutral</span><span>Extreme greed 100</span></div>
    </section>
  )
}

export const Text = ({ block }: { block: Block }) => (
  <section className={`block prose ${block.tone}`}>{block.title && <h3>{block.title}</h3>}{String(block.body).split('\n').map((p, i) => <p key={i}>{p}</p>)}</section>
)

export function Menu({ block, run, first }: { block: Block; run: Run; first: number }) {
  return (
    <section className="block">
      {block.title && <header><h3>{block.title}</h3></header>}
      <ol className="menu">
        {block.items.map((m: any, i: number) => (
          <li key={m.command + i}><button onClick={(e) => run(m.command, e.ctrlKey || e.metaKey)} title={m.command}><i>{first + i}</i><b>{m.label}</b><span>{m.desc}</span></button></li>
        ))}
      </ol>
    </section>
  )
}

export function News({ block, run }: { block: Block; run: Run }) {
  const [open, setOpen] = useState(-1)
  return (
    <section className="block news">
      {block.items.map((n: any, i: number) => (
        <article key={n.url + i}>
          <time>{format(n.time, 'datetime').replace(' UTC', '')}</time>
          <div>
            <button className="headline" aria-expanded={open === i} onClick={() => setOpen(open === i ? -1 : i)}>{n.headline}</button>
            <p className="meta">
              <span className={n.kind === 'official' || n.kind === 'regulatory' ? 'official' : ''}>{n.publisher}</span>
              {n.others.length > 0 && <span>+{n.others.length} more</span>}
              {n.events.map((e: string) => <Badge key={e} text={e} />)}
              {n.symbols.slice(0, 5).map((s: string) => <button key={s} className="link" onClick={(e) => run(`${s} DES`, e.ctrlKey)}>{s}</button>)}
              {n.tone !== null && n.tone !== 0 && <span className={direction(n.tone)} title="Rule-based tone of the headline, -1 to 1">tone {format(n.tone, 'chg')}</span>}
            </p>
            {open === i && (
              <div className="story">
                <p>{n.summary || 'The publisher supplied no summary.'}</p>
                <a href={n.url} target="_blank" rel="noopener noreferrer">Read at {n.publisher}</a>
                {n.others.map((o: any) => <a key={o.url} href={o.url} target="_blank" rel="noopener noreferrer">{o.publisher}: {o.headline}</a>)}
              </div>
            )}
          </div>
        </article>
      ))}
    </section>
  )
}

export function Keys({ block, reload }: { block: Block; reload: () => void }) {
  const [msg, setMsg] = useState('')
  const save = async (id: string, input: HTMLInputElement) => {
    try {
      const r = await api.setKey(id, input.value)
      setMsg(r.configured ? 'Key saved.' : 'Key removed.')
      input.value = ''
      reload()
    } catch (e) {
      setMsg((e as Error).message)
    }
  }
  return (
    <section className="block keys">
      <header><h3>{block.title}</h3></header>
      {block.items.map((k: any) => (
        <form key={k.id} onSubmit={(e) => { e.preventDefault(); void save(k.id, e.currentTarget.elements.namedItem('key') as HTMLInputElement) }}>
          <b>{k.name}</b><Badge text={k.configured ? 'ON' : 'NOT SET'} />
          <input name="key" type="password" autoComplete="off" aria-label={`${k.name} API key`} placeholder={k.configured ? 'Leave empty and save to remove' : 'Paste key'} />
          <button type="submit">Save</button>
          {k.signup && <a href={k.signup} target="_blank" rel="noopener noreferrer">Get a free key</a>}
          <span className="muted">{k.limits}. {k.notes}</span>
        </form>
      ))}
      <p role="status">{msg}</p>
    </section>
  )
}

export function Upload({ block, run }: { block: Block; run: Run }) {
  const [msg, setMsg] = useState('')
  return (
    <section className="block prose">
      <p>{block.title}</p>
      <form className="params" onSubmit={async (e) => {
        e.preventDefault()
        const f = new FormData(e.currentTarget)
        const file = f.get('file') as File
        if (!file?.size) return setMsg('Choose a file first.')
        try {
          const r = await api.upload(block.endpoint, { filename: file.name, ...Object.fromEntries(block.fields.map((x: any) => [x.name, String(f.get(x.name) ?? '')])) }, file)
          if (r.command) run(r.command)
          else setMsg(`Stored ${r.chunks} passages.`)
        } catch (err) {
          setMsg((err as Error).message)
        }
      }}>
        {block.fields.map((x: any) => <label key={x.name}><span>{x.label}</span><input name={x.name} size={14} /></label>)}
        <label><span>File</span><input type="file" name="file" accept={block.accept} /></label>
        <button type="submit">Upload</button>
      </form>
      <p role="status" className="down">{msg}</p>
    </section>
  )
}
