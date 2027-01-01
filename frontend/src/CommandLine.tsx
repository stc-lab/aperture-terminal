import { useEffect, useId, useRef, useState } from 'react'
import { api } from './api'
import type { Run, Suggestion } from './types'

type Props = { symbol: string; line: string; active: boolean; menu: string[]; recall: string[]; run: Run; back: () => void; inputRef: React.RefObject<HTMLInputElement | null> }

export function CommandLine({ symbol, line, active, menu, recall, run, back, inputRef }: Props) {
  const [text, setText] = useState('')
  const [items, setItems] = useState<Suggestion[]>([])
  const [pick, setPick] = useState(-1)
  const [seen, setSeen] = useState(-1)
  const list = useId()
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined)
  const abort = useRef<AbortController>(undefined)

  const cancel = () => {
    clearTimeout(timer.current)
    abort.current?.abort()
    setItems([])
    setPick(-1)
  }
  useEffect(() => () => cancel(), [])

  const change = (value: string) => {
    setText(value)
    setSeen(-1)
    cancel()
    if (!value.trim() || /^\d+$/.test(value.trim())) return
    timer.current = setTimeout(() => {
      abort.current = new AbortController()
      api.suggest(value, abort.current.signal).then(setItems, () => {})
    }, 90)
  }
  const go = (command: string, next = false) => {
    cancel()
    setText('')
    setSeen(-1)
    const n = /^\d{1,3}$/.test(command.trim()) ? menu[+command - 1] : undefined
    run(n ?? command.trim(), next)
  }
  const key = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter') {
      e.preventDefault()
      const chosen = pick >= 0 ? items[pick].command : text
      if (chosen.trim()) go(chosen, e.ctrlKey || e.metaKey)
    } else if (e.key === 'Escape') {
      if (items.length) cancel()
      else if (text) change('')
      else back()
    } else if (e.key === 'Tab' && items.length && !e.shiftKey) {
      e.preventDefault()
      change(items[Math.max(pick, 0)].command + ' ')
    } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault()
      const step = e.key === 'ArrowDown' ? 1 : -1
      if (items.length) setPick((p) => Math.max(-1, Math.min(items.length - 1, p + step)))
      else {
        const at = Math.max(-1, Math.min(recall.length - 1, seen - step))
        setSeen(at)
        setText(at < 0 ? '' : recall[at])
      }
    }
  }
  return (
    <div className="cmd">
      {symbol && <button className="chip" title="Loaded security: open its description" onClick={() => go(`${symbol} DES`)}>{symbol}</button>}
      <input
        ref={inputRef} value={text} onChange={(e) => change(e.target.value)} onKeyDown={key} onBlur={() => setTimeout(cancel, 150)}
        placeholder={active ? 'Security, function or search' : line} aria-label="Command line" role="combobox" aria-expanded={items.length > 0} aria-controls={list}
        aria-activedescendant={pick >= 0 ? `${list}-${pick}` : undefined} autoComplete="off" autoCapitalize="characters" spellCheck={false} name="command"
      />
      <button className="go" onMouseDown={(e) => e.preventDefault()} onClick={() => (text.trim() ? go(text) : inputRef.current?.focus())}>GO</button>
      {items.length > 0 && (
        <ul id={list} role="listbox" className="suggest">
          {items.map((s, i) => (
            <li key={s.kind + s.text + i} id={`${list}-${i}`} role="option" aria-selected={i === pick} onMouseDown={(e) => { e.preventDefault(); go(s.command, e.ctrlKey) }}>
              <b>{s.text}</b><span>{s.detail}</span><i>{s.tag}</i>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
