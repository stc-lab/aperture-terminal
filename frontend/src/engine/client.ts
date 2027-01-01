/** The page's side of the engine: looks like fetch and WebSocket to the rest of the interface. */
import type { Socket } from '../backend'
import { budget, concerns, look } from './device'
import type { FromWorker, ToWorker } from './protocol'

type Boot = { text: string; error: string; ask?: string[]; go?: () => void }
let boot: Boot = { text: 'Starting', error: '' }
let storageError = ''
const watchers = new Set<() => void>()
const changed = () => watchers.forEach((f) => f())
const waiting = new Map<number, { ok: (r: any) => void; bad: (e: Error) => void }>()
let next = 1
let worker: Worker
let live: EngineSocket | null = null

const post = (m: ToWorker, transfer: Transferable[] = []) => worker.postMessage(m, transfer)

/** One tab at a time: two engines would overwrite each other's files. The lock is held until this tab closes. */
const alone = new Promise<void>((ok) => {
  if (!navigator.locks) return ok()
  void navigator.locks.request('aperture-engine', { ifAvailable: true }, (lock) => {
    if (lock) return ok(), new Promise(() => {})
    boot = { text: 'Aperture is already open in another tab of this browser. Close that tab and this one will start.', error: '' }
    changed()
    void navigator.locks.request('aperture-engine', () => (ok(), new Promise(() => {})))
  })
})

/** A device that may struggle is asked once, so the page never freezes a phone or uses up a data plan unasked. */
const ASKED = 'aperture.device-ok'
const agreed = alone.then(look).then(async (d) => {
  const ask = concerns(d)
  if (ask.length && !localStorage.getItem(ASKED)) {
    await new Promise<void>((go) => { boot = { text: '', error: '', ask, go }; changed() })
    try { localStorage.setItem(ASKED, '1') } catch { /* asked again next time */ }
    boot = { text: 'Starting', error: '' }
    changed()
  }
  return budget(d)
})

const ready = agreed.then((memoryMb) => new Promise<void>((ok, bad) => {
  const fail = (error: string) => {
    boot = { ...boot, error }
    changed()
    bad(new Error(error))
    waiting.forEach((w) => w.bad(new Error('The engine stopped working. Reload the page to restart it.')))
    waiting.clear()
  }
  worker = new Worker(new URL('./worker.ts', import.meta.url), { type: 'module' })
  worker.onerror = (e) => fail(e.message || 'This browser could not start the engine')
  worker.onmessage = ({ data: m }: MessageEvent<FromWorker>) => {
    if (m.is === 'progress') { boot = { text: m.text, error: '' }; changed() }
    else if (m.is === 'ready') ok()
    else if (m.is === 'failed') fail(m.error)
    else if (m.is === 'message') live?.onmessage?.({ data: m.text })
    else if (m.is === 'storage') { if (m.error !== storageError) { storageError = m.error; changed() } }
    else { waiting.get(m.id)?.ok(m); waiting.delete(m.id) }
  }
  post({ do: 'start', base: new URL('./', document.baseURI).href, memoryMb })
  addEventListener('pagehide', () => post({ do: 'save' }))
  document.addEventListener('visibilitychange', () => document.hidden && post({ do: 'save' }))
}))
ready.catch(() => {})

function ask<T>(build: (id: number) => ToWorker, signal?: AbortSignal | null, transfer: Transferable[] = []): Promise<T> {
  const id = next++
  return new Promise((ok, bad) => {
    waiting.set(id, { ok, bad })
    signal?.addEventListener('abort', () => {
      if (!waiting.delete(id)) return
      post({ do: 'cancel', id })
      bad(new DOMException('Cancelled', 'AbortError'))
    })
    post(build(id), transfer)
  })
}

export async function request(path: string, init: RequestInit = {}): Promise<Response> {
  await ready
  if (init.signal?.aborted) throw new DOMException('Cancelled', 'AbortError')
  const body = init.body == null ? undefined : await new Response(init.body).arrayBuffer()
  const r = await ask<{ status: number; type: string; body: ArrayBuffer }>((id) => ({ do: 'request', id, method: init.method ?? 'GET', path, body }), init.signal, body && [body])
  return new Response(r.body, { status: r.status, headers: { 'content-type': r.type } })
}

class EngineSocket implements Socket {
  readyState = 1
  onopen: Socket['onopen'] = null
  onmessage: Socket['onmessage'] = null
  onclose: Socket['onclose'] = null
  send(text: string) { post({ do: 'say', text }) }
}
export async function socket(): Promise<Socket> {
  await ready
  live = new EngineSocket()
  queueMicrotask(() => setTimeout(() => { post({ do: 'open' }); live?.onopen?.() }))
  return live
}

async function manage(build: (id: number) => ToWorker): Promise<ArrayBuffer | undefined> {
  await ready
  const r = await ask<{ error?: string; body?: ArrayBuffer }>(build)
  if (r.error) throw new Error(r.error)
  return r.body
}
export const backup = async () => new Blob([(await manage((id) => ({ do: 'backup', id })))!], { type: 'application/zip' })
export const restore = async (file: File) => { const body = await file.arrayBuffer(); await manage((id) => ({ do: 'restore', id, body })) }
export const erase = () => manage((id) => ({ do: 'erase', id }))

export const watch = (f: () => void) => (watchers.add(f), () => void watchers.delete(f))
export const bootState = () => boot
export const storageState = () => storageError
