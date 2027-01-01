/** What the browser tells about this device. Most browsers say little, so an unknown value never blocks anything. */
export type Device = { memoryGb?: number; phone: boolean; saveData: boolean; storageMb?: number }

export async function look(): Promise<Device> {
  const n = navigator as Navigator & { deviceMemory?: number; connection?: { saveData?: boolean }; userAgentData?: { mobile: boolean } }
  const space = await n.storage?.estimate?.().catch(() => undefined)
  return {
    memoryGb: n.deviceMemory,
    phone: n.userAgentData?.mobile || /Android|iPhone|iPad|Mobile/.test(n.userAgent) || (/Macintosh/.test(n.userAgent) && n.maxTouchPoints > 1), // iPads say Macintosh
    saveData: !!n.connection?.saveData,
    storageMb: space?.quota == null ? undefined : (space.quota - (space.usage ?? 0)) / 2 ** 20,
  }
}

/** Reasons to ask before loading the engine, in plain words. Empty when the device is fine. */
export function concerns(d: Device): string[] {
  const out: string[] = []
  if (d.memoryGb != null && d.memoryGb < 4) out.push(`This device reports about ${d.memoryGb} GB of memory.`)
  else if (d.phone) out.push('This looks like a phone or tablet.')
  if (d.saveData) out.push('Data saving is switched on, and the first visit downloads about 70 MB.')
  if (d.storageMb != null && d.storageMb < 300) out.push(`This browser has only ${Math.max(0, Math.round(d.storageMb))} MB of space left for the site, so your changes may not be saved.`)
  return out
}

/** Memory in MB that the engine may use before it drops its caches. */
export const budget = (d: Device) => (d.phone || (d.memoryGb != null && d.memoryGb < 4) ? 700 : d.memoryGb != null && d.memoryGb < 8 ? 1000 : 1500)
