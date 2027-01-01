import { send } from './backend'
import type { Command, Meta, Suggestion, ViewData } from './types'

export class ApiError extends Error {}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response
  try {
    res = await send(path, init)
  } catch (e) {
    if ((e as Error).name === 'AbortError') throw e
    throw new ApiError('The terminal engine is not answering. Check that it is still running.')
  }
  const body = await res.json().catch(() => null)
  if (!res.ok) throw new ApiError(body?.error ?? (typeof body?.detail === 'string' ? body.detail : `Request failed (${res.status})`))
  return body as T
}
const post = (body: unknown, signal?: AbortSignal): RequestInit => ({
  method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body), signal,
})

export const api = {
  meta: () => call<Meta>('/api/meta'),
  parse: (line: string, context: string) => call<Command>('/api/command', post({ line, context })),
  run: (c: Command, signal?: AbortSignal) => call<ViewData>(`/api/run/${c.code}`, post({ params: c.params }, signal)),
  suggest: (q: string, signal: AbortSignal) => call<Suggestion[]>(`/api/suggest?q=${encodeURIComponent(q)}`, { signal }),
  setKey: (id: string, value: string) => call<{ configured: boolean }>('/api/keys', post({ id, value })),
  workspaces: () => call<Record<string, unknown>>('/api/workspaces'),
  saveWorkspace: (name: string, layout: unknown) => call('/api/workspaces', post({ name, layout })),
  deleteWorkspace: (name: string) => call(`/api/workspaces/${encodeURIComponent(name)}`, { method: 'DELETE' }),
  report: async (title: string, sections: { code: string; line: string; params: Record<string, unknown> }[]) => {
    const res = await send('/api/report', post({ title, sections }))
    if (!res.ok) throw new ApiError((await res.json().catch(() => null))?.error ?? 'The report could not be built')
    return res.blob()
  },
  upload: (endpoint: string, query: Record<string, string>, file: File) =>
    call<Record<string, any>>(`${endpoint}?${new URLSearchParams(query)}`, { method: 'POST', body: file }),
}
