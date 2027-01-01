/// <reference lib="webworker" />
/** Runs the Python engine away from the page, and keeps its files in this browser's IndexedDB. */
import type { FromWorker, ToWorker } from './protocol'

const HOME = '/home/aperture'
const SAVE_EVERY = 20_000
let engine: any
let fs: any
let dirty = false
let saving: Promise<void> | null = null

const tell = (m: FromWorker, transfer: Transferable[] = []) => self.postMessage(m, { transfer })
const sync = (load: boolean) => new Promise<void>((ok, bad) => fs.syncfs(load, (e: unknown) => (e ? bad(e) : ok())))

/** Write changed files to IndexedDB. Overlapping calls would race, so they queue. */
async function save(): Promise<boolean> {
  while (saving) await saving
  dirty = false
  let ok = true
  saving = sync(false).then(() => tell({ is: 'storage', error: '' }), (e) => {
    ok = false
    dirty = true
    tell({ is: 'storage', error: e?.name === 'QuotaExceededError' ? 'This browser has no space left for the site, so recent changes are not saved.' : `Recent changes could not be saved in this browser (${e?.name ?? 'unknown error'}).` })
  })
  await saving
  saving = null
  return ok
}

async function start(base: string, memoryMb: number) {
  const get = async (path: string, init?: RequestInit) => {
    const r = await fetch(base + path, init)
    if (!r.ok) throw new Error(`${path} is missing from this site (HTTP ${r.status})`)
    return r
  }
  tell({ is: 'progress', text: 'Loading Python' })
  const [info, manifest, { loadPyodide }] = await Promise.all([
    get('engine/engine.json', { cache: 'no-cache' }).then((r) => r.json()), get('data/manifest.json', { cache: 'no-cache' }).then((r) => r.text()),
    import(/* @vite-ignore */ `${base}engine/pyodide.mjs`),
  ])
  const code = get(`engine/${info.code}`).then((r) => r.arrayBuffer())
  code.catch(() => {}) // reported where it is awaited
  const py = await loadPyodide({ indexURL: `${base}engine/`, stdout: () => {}, stderr: (m: string) => console.info(m) })
  /** Download together, then install one by one: installing together takes more than twice as long. */
  const load = async (names: string[], files: string[], show: boolean) => {
    for (const f of files) fetch(`${base}engine/${f}`).then((r) => r.arrayBuffer()).catch(() => {})
    const failed: string[] = []
    for (const [i, name] of names.entries()) {
      if (show) tell({ is: 'progress', text: `Loading the calculation libraries: ${i + 1} of ${names.length}` })
      await py.loadPackage(name, { messageCallback: () => {}, errorCallback: (m: string) => failed.push(m) })
      if (failed.length) throw new Error(failed[0])
    }
  }
  await load(info.first, info.firstFiles, true)
  fs = py.FS
  fs.mkdirTree(HOME)
  fs.mount(fs.filesystems.IDBFS, {}, HOME)
  tell({ is: 'progress', text: 'Starting the engine and opening your saved data' })
  await sync(true)
  py.unpackArchive(await code, 'zip', { extractDir: '/app' })
  let more: Promise<void> | null = null
  const later = () => (more ??= load(info.later, info.laterFiles, false).catch((e) => { more = null; throw e }))
  py.runPython('import sys; sys.path.insert(0, "/app")')
  const { Engine } = py.pyimport('aperture.browser.engine')
  engine = Engine(HOME, base, manifest, later, (text: string) => tell({ is: 'message', text }), memoryMb)
  await engine.start()
  tell({ is: 'ready' })
  setTimeout(() => later().catch(() => {}), 1500) // a function that needs these waits for them, and retries if this failed
  setInterval(() => dirty && void save(), SAVE_EVERY)
}

async function handle(m: ToWorker) {
  if (m.do === 'start') await start(m.base, m.memoryMb).catch((e) => tell({ is: 'failed', error: String(e?.message ?? e).trim().split('\n').pop()! }))
  else if (m.do === 'request') {
    const r = await engine.request(m.id, m.method, m.path, m.body && new Uint8Array(m.body))
    dirty = true
    if (r.changed) await save()
    const body = r.body.slice().buffer
    tell({ is: 'answer', id: m.id, status: r.status, type: r.type, body }, [body])
  } else if (m.do === 'cancel') engine.cancel(m.id)
  else if (m.do === 'open') engine.open_socket()
  else if (m.do === 'say') engine.socket_send(m.text)
  else if (m.do === 'save') { if (engine && dirty) await save() }
  else {
    try {
      const out = m.do === 'backup' ? engine.backup() : m.do === 'restore' ? await engine.restore(new Uint8Array(m.body)) : await engine.erase()
      if (m.do !== 'backup' && !(await save())) throw new Error('The change could not be saved in this browser')
      tell({ is: 'done', id: m.id, body: out?.slice().buffer })
    } catch (e) {
      tell({ is: 'done', id: m.id, error: String((e as Error).message).trim().split('\n').pop()!.replace(/^\w+Error: /, '') })
    }
  }
}

self.onmessage = (e: MessageEvent<ToWorker>) => {
  handle(e.data).catch((err) => {
    console.error(err)
    if ('id' in e.data && e.data.do === 'request') {
      const body = new TextEncoder().encode(JSON.stringify({ error: 'The engine stopped working. Reload the page to restart it.' })).buffer as ArrayBuffer
      tell({ is: 'answer', id: e.data.id, status: 500, type: 'application/json', body }, [body])
    }
  })
}
