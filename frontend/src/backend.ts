/** Where requests go: to the local server, or in the browser edition to the engine running inside this page. */
export const BROWSER = import.meta.env.MODE === 'browser'

export interface Socket {
  readyState: number
  onopen: (() => void) | null
  onmessage: ((e: { data: string }) => void) | null
  onclose: (() => void) | null
  send(text: string): void
}

const engine = () => import('./engine/client')

export const send: typeof fetch = BROWSER ? async (path, init) => (await engine()).request(String(path), init) : (path, init) => fetch(path, init)

export async function openSocket(): Promise<Socket> {
  if (BROWSER) return (await engine()).socket()
  return new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`) as Socket
}
