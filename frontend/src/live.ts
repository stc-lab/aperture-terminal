import { useEffect, useState, useSyncExternalStore } from 'react'
import { openSocket, type Socket } from './backend'
import type { Tick } from './types'

type Status = { status: string; feed: string }
const ticks = new Map<string, Tick>()
const watchers = new Map<string, Set<() => void>>()
const wanted = new Map<symbol, string[]>()
const statusWatchers = new Set<() => void>()
const alertWatchers = new Set<(message: string) => void>()
let status: Status = { status: 'offline', feed: '' }
let socket: Socket | null = null
let opening = false
let retry = 0
let timer: ReturnType<typeof setTimeout> | undefined

function setStatus(s: Status) {
  status = s
  statusWatchers.forEach((f) => f())
}
function sendWanted() {
  if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ subscribe: [...new Set([...wanted.values()].flat())] }))
}

export function connect() {
  if (socket || opening) return
  opening = true
  openSocket().then(attach, () => {}).finally(() => { opening = false }) // the browser edition reports its own failures
}

function attach(s: Socket) {
  socket = s
  socket.onopen = () => {
    retry = 0
    sendWanted()
  }
  socket.onmessage = (e) => {
    const m = JSON.parse(e.data)
    if (m.type === 'tick') {
      ticks.set(m.id, m)
      watchers.get(m.id)?.forEach((f) => f())
    } else if (m.type === 'status') setStatus({ status: m.status, feed: m.feed })
    else if (m.type === 'alert') alertWatchers.forEach((f) => f(m.message))
  }
  socket.onclose = () => {
    socket = null
    ticks.clear() // old prices must not look live
    watchers.forEach((set) => set.forEach((f) => f()))
    setStatus({ status: 'offline', feed: '' })
    clearTimeout(timer)
    timer = setTimeout(connect, Math.min(30_000, 1000 * 2 ** retry++))
  }
}

export function useSubscription(ids: string[]) {
  const key = ids.join('|')
  useEffect(() => {
    if (!key) return
    const token = Symbol()
    wanted.set(token, key.split('|'))
    sendWanted()
    return () => {
      wanted.delete(token)
      sendWanted()
    }
  }, [key])
}

export function useTick(id: string): Tick | undefined {
  return useSyncExternalStore(
    (cb) => {
      const set = watchers.get(id) ?? new Set()
      watchers.set(id, set.add(cb))
      return () => void set.delete(cb)
    },
    () => ticks.get(id),
  )
}

export function useStatus(): Status {
  return useSyncExternalStore((cb) => (statusWatchers.add(cb), () => void statusWatchers.delete(cb)), () => status)
}

export function useAlerts(): [string[], () => void] {
  const [items, set] = useState<string[]>([])
  useEffect(() => {
    const f = (m: string) => set((x) => [m, ...x].slice(0, 5))
    alertWatchers.add(f)
    return () => void alertWatchers.delete(f)
  }, [])
  return [items, () => set([])]
}
