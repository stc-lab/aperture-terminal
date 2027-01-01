export type Param = { name: string; kind: string; default: unknown; label: string; choices: string[]; advanced: boolean }
export type Fn = {
  code: string; title: string; category: string; summary: string; usage: string; aliases: string[]; needsSymbol: boolean
  mutates: boolean; assetClasses: string[]; source: string; params: Param[]
}
export type Meta = { version: string; categories: string[]; functions: Fn[] }
export type Command = { code: string; params: Record<string, unknown> }
export type Prov = {
  provider: string; name: string; dataset: string; url: string; licence: string; note: string; attribution: string
  freshness: string; observed_at: string | null; retrieved_at: string | null
}
export type Block = { type: string; title?: string; [key: string]: any }
export type ViewData = {
  code: string; title: string; params: Record<string, unknown>; symbol: string; blocks: Block[]; warnings: string[]
  live: string[]; refresh: number; generatedAt: string; provenance: Prov[]
}
export type Tick = { id: string; last: number; bid: number | null; ask: number | null; prev: number | null; volume: number | null; t: string; source: string }
export type Suggestion = { kind: string; text: string; detail: string; tag: string; command: string }
/** Runs a command line. `next` opens it in the neighbouring panel. */
export type Run = (command: string, next?: boolean) => void
