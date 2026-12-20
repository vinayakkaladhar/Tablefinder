import { useId, useRef, useState } from 'react'
import { Icon } from './Icon'

export interface Option {
  value: string
  label: string
}

interface Props {
  label: React.ReactNode
  options: Option[]
  placeholder: string
  /** Single choice: one value or null. Multiple: the chosen values. */
  value: string | null | string[]
  onChange: (value: string | null | string[]) => void
  multiple?: boolean
  max?: number
  helper?: string
}

const MAX_SHOWN = 80 // keeps the list quick; typing narrows it down

/** A searchable select (ARIA combobox). With `multiple`, choices show as removable chips. */
export function Combobox({ label, options, placeholder, value, onChange, multiple, max, helper }: Props) {
  const id = useId()
  const listId = `${id}-list`
  const inputRef = useRef<HTMLInputElement>(null)
  const [query, setQuery] = useState('')
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)

  const chosen = multiple ? (value as string[]) : value ? [value as string] : []
  const atMax = multiple && max !== undefined && chosen.length >= max
  const labelOf = (v: string) => options.find((o) => o.value === v)?.label ?? v

  const q = query.trim().toLowerCase()
  const pool = multiple ? options.filter((o) => !chosen.includes(o.value)) : options
  const matches = (q ? pool.filter((o) => o.label.toLowerCase().includes(q)) : pool).slice(0, MAX_SHOWN)

  function pick(option: Option) {
    if (multiple) {
      if (!atMax) onChange([...chosen, option.value])
      setQuery('')
      inputRef.current?.focus()
    } else {
      onChange(option.value)
      setQuery('')
      setOpen(false)
    }
    setActive(0)
  }

  function remove(v: string) {
    onChange(multiple ? chosen.filter((c) => c !== v) : null)
  }

  function onKeyDown(e: React.KeyboardEvent<HTMLInputElement>) {
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setOpen(true)
      setActive((i) => Math.min(i + 1, matches.length - 1))
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setActive((i) => Math.max(i - 1, 0))
    } else if (e.key === 'Enter' && open && matches[active]) {
      e.preventDefault()
      pick(matches[active])
    } else if (e.key === 'Escape') {
      setOpen(false)
    } else if (e.key === 'Backspace' && !query && multiple && chosen.length) {
      remove(chosen[chosen.length - 1])
    }
  }

  const showList = open && !atMax
  const singleText = !multiple && value && !open ? labelOf(value as string) : query

  return (
    <div className="space-y-2">
      <label htmlFor={id} className="field-label">
        {label}
      </label>
      <div className="relative">
        <div className="field flex min-h-11 flex-wrap items-center gap-1.5 focus-within:border-primary-container">
          {multiple &&
            chosen.map((v) => (
              <span
                key={v}
                className="inline-flex items-center gap-1 rounded-full border border-primary-container/40 bg-primary-container/10 py-0.5 pl-2.5 pr-1 text-label-md text-primary"
              >
                {labelOf(v)}
                <button
                  type="button"
                  onClick={() => remove(v)}
                  aria-label={`Remove ${labelOf(v)}`}
                  className="rounded-full p-0.5 hover:bg-primary-container/20"
                >
                  <Icon name="close" size={14} />
                </button>
              </span>
            ))}
          <input
            ref={inputRef}
            id={id}
            role="combobox"
            aria-expanded={showList}
            aria-controls={listId}
            aria-autocomplete="list"
            aria-activedescendant={showList && matches[active] ? `${listId}-${active}` : undefined}
            autoComplete="off"
            className="min-h-7 min-w-24 flex-1 bg-transparent text-on-surface placeholder:text-outline focus:outline-none"
            placeholder={atMax ? `Up to ${max} chosen` : chosen.length && multiple ? 'Add more…' : placeholder}
            value={singleText}
            disabled={atMax}
            onChange={(e) => {
              setQuery(e.target.value)
              setOpen(true)
              setActive(0)
            }}
            onFocus={() => setOpen(true)}
            onBlur={() => setOpen(false)}
            onKeyDown={onKeyDown}
          />
          {!multiple && value ? (
            <button
              type="button"
              onClick={() => remove(value as string)}
              aria-label="Clear location"
              className="text-outline hover:text-on-surface"
            >
              <Icon name="close" size={18} />
            </button>
          ) : (
            <Icon name="expand_more" size={20} className="text-outline" />
          )}
        </div>
        {showList && (
          <ul
            id={listId}
            role="listbox"
            className="absolute z-30 mt-1.5 max-h-64 w-full overflow-auto rounded-xl border border-outline-variant bg-surface-container py-1 shadow-card"
          >
            {matches.length === 0 && <li className="px-3 py-2 text-body-sm text-outline">No matches</li>}
            {matches.map((o, i) => (
              <li
                key={o.value}
                id={`${listId}-${i}`}
                role="option"
                aria-selected={i === active}
                onMouseDown={(e) => {
                  e.preventDefault()
                  pick(o)
                }}
                onMouseEnter={() => setActive(i)}
                className={`cursor-pointer px-3 py-2 text-body-md ${
                  i === active ? 'bg-surface-container-high text-on-surface' : 'text-on-surface-variant'
                }`}
              >
                {o.label}
              </li>
            ))}
          </ul>
        )}
      </div>
      {helper && <p className="text-body-sm text-outline">{helper}</p>}
    </div>
  )
}
