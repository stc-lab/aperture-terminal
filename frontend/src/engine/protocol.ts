export type ToWorker =
  | { do: 'start'; base: string; memoryMb: number }
  | { do: 'request'; id: number; method: string; path: string; body?: ArrayBuffer }
  | { do: 'cancel'; id: number }
  | { do: 'open' }
  | { do: 'say'; text: string }
  | { do: 'save' }
  | { do: 'backup'; id: number }
  | { do: 'restore'; id: number; body: ArrayBuffer }
  | { do: 'erase'; id: number }

export type FromWorker =
  | { is: 'progress'; text: string }
  | { is: 'ready' }
  | { is: 'failed'; error: string }
  | { is: 'answer'; id: number; status: number; type: string; body: ArrayBuffer }
  | { is: 'done'; id: number; error?: string; body?: ArrayBuffer }
  | { is: 'message'; text: string }
  | { is: 'storage'; error: string }
