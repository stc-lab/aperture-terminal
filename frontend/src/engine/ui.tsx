/** The few controls only the browser edition has: a loading screen, and control over the data kept in this browser. */
import { useRef, useState, useSyncExternalStore } from 'react'
import { download } from '../format'
import { backup, bootState, erase, restore, storageState, watch } from './client'

export function Boot() {
  const b = useSyncExternalStore(watch, bootState)
  if (b.ask) return (
    <main className="boot">
      <div role="alert">{b.ask.map((t) => <p key={t}>{t}</p>)}</div>
      <p className="muted">Aperture needs about 400 MB of memory in this page and works best on a computer. Nothing has been loaded yet. If it is too much for this device, closing the tab ends it completely.</p>
      <button onClick={b.go}>Start anyway</button>
    </main>
  )
  return (
    <main className="boot">
      {b.error ? <><p role="alert">The engine could not start: {b.error}</p><p className="muted">Your saved data has not been changed.</p><button onClick={() => location.reload()}>Try again</button></>
        : <><p role="status">{b.text}</p><p className="muted">Everything runs in this page, and your settings, keys and data stay in this browser. The first visit downloads about 70 MB; later visits reuse it.</p></>}
    </main>
  )
}

export function BrowserData() {
  const file = useRef<HTMLInputElement>(null)
  const [busy, setBusy] = useState(false)
  const problem = useSyncExternalStore(watch, storageState)
  const act = async (job: () => Promise<unknown>) => {
    setBusy(true)
    await job().catch((e) => alert(e.message))
    setBusy(false)
  }
  const pick = (value: string) => {
    if (value === 'backup') void act(async () => download(`aperture-backup-${new Date().toISOString().slice(0, 10)}.zip`, await backup()))
    else if (value === 'restore') file.current!.click()
    else if (confirm('Erase everything Aperture keeps in this browser: portfolios, notes, alerts, workspaces, API keys and downloaded data? This cannot be undone.')) {
      void act(async () => { await erase(); fresh() })
    }
  }
  return (
    <>
      {problem && <span className="stream offline" role="alert" title={problem}><i />Not saved</span>}
      <select aria-label="Browser data" value="" disabled={busy} title="This edition keeps your data in this browser only" onChange={(e) => pick(e.target.value)}>
        <option value="" disabled>{busy ? 'Working' : 'Browser data'}</option>
        <option value="backup">Download a backup (without API keys)</option>
        <option value="restore">Restore a backup…</option>
        <option value="erase">Erase everything…</option>
      </select>
      <input ref={file} type="file" accept=".zip" hidden aria-label="Backup file" onChange={(e) => {
        const f = e.target.files?.[0]
        e.target.value = ''
        if (f && confirm(`Replace the data in this browser with ${f.name}? API keys stay as they are.`)) void act(async () => { await restore(f); location.reload() })
      }} />
    </>
  )
}

function fresh() {
  for (const k of Object.keys(localStorage)) if (k.startsWith('aperture.')) localStorage.removeItem(k)
  location.reload()
}
