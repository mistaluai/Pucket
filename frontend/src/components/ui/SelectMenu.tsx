import { useEffect, useId, useRef, useState } from 'react'
import type { KeyboardEvent as ReactKeyboardEvent } from 'react'

export type SelectOption = {
  value: string
  label: string
}

type SelectMenuProps = {
  label: string
  value: string
  options: readonly SelectOption[]
  onChange: (value: string) => void
  disabled?: boolean
  placement?: 'bottom' | 'top'
  align?: 'left' | 'right'
  compact?: boolean
}

const chevronIcon = (
  <svg
    className="ui-select__chevron"
    width="14"
    height="14"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    strokeWidth="1.8"
    strokeLinecap="round"
    strokeLinejoin="round"
    aria-hidden="true"
  >
    <path d="m7 10 5 5 5-5" />
  </svg>
)

const checkIcon = (
  <svg
    className="ui-select__check"
    width="14"
    height="14"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    strokeWidth="2"
    strokeLinecap="round"
    strokeLinejoin="round"
    aria-hidden="true"
  >
    <path d="m5 12 5 5L20 7" />
  </svg>
)

export function SelectMenu({
  label,
  value,
  options,
  onChange,
  disabled = false,
  placement = 'bottom',
  align = 'left',
  compact = false,
}: SelectMenuProps) {
  const [open, setOpen] = useState(false)
  const [highlightedIndex, setHighlightedIndex] = useState(0)
  const wrapRef = useRef<HTMLDivElement>(null)
  const triggerRef = useRef<HTMLButtonElement>(null)
  const listboxRef = useRef<HTMLDivElement>(null)
  const labelId = useId()
  const triggerId = useId()
  const listboxId = useId()

  const selectedOption = options.find((opt) => opt.value === value) ?? options[0]

  useEffect(() => {
    if (!open) return
    const selectedIdx = options.findIndex((opt) => opt.value === value)
    setHighlightedIndex(selectedIdx >= 0 ? selectedIdx : 0)

    const onPointerDown = (event: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(event.target as Node)) {
        setOpen(false)
      }
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setOpen(false)
        triggerRef.current?.focus()
      }
    }
    window.addEventListener('mousedown', onPointerDown)
    window.addEventListener('keydown', onKeyDown)
    return () => {
      window.removeEventListener('mousedown', onPointerDown)
      window.removeEventListener('keydown', onKeyDown)
    }
  }, [open, options, value])

  useEffect(() => {
    if (!open || !listboxRef.current) return
    const items = listboxRef.current.querySelectorAll<HTMLElement>('[role="option"]')
    items[highlightedIndex]?.scrollIntoView?.({ block: 'nearest' })
  }, [open, highlightedIndex])

  function handleTriggerKeyDown(event: ReactKeyboardEvent<HTMLButtonElement>) {
    if (disabled || options.length === 0) return
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault()
      if (!open) {
        setOpen(true)
        return
      }
      setHighlightedIndex((prev) =>
        event.key === 'ArrowDown'
          ? (prev + 1) % options.length
          : (prev - 1 + options.length) % options.length,
      )
    } else if (event.key === 'Home' && open) {
      event.preventDefault()
      setHighlightedIndex(0)
    } else if (event.key === 'End' && open) {
      event.preventDefault()
      setHighlightedIndex(options.length - 1)
    } else if ((event.key === 'Enter' || event.key === ' ') && open) {
      event.preventDefault()
      const target = options[highlightedIndex]
      if (target) {
        onChange(target.value)
      }
      setOpen(false)
    }
  }

  return (
    <div
      className={`ui-select${open ? ' is-open' : ''}${compact ? ' ui-select--compact' : ''}`}
      ref={wrapRef}
    >
      <label id={labelId} htmlFor={triggerId} className="ui-select__label">
        {label}
      </label>
      <button
        id={triggerId}
        ref={triggerRef}
        type="button"
        role="combobox"
        aria-labelledby={labelId}
        aria-expanded={open}
        aria-haspopup="listbox"
        aria-controls={listboxId}
        disabled={disabled}
        className="ui-select__trigger"
        onClick={() => setOpen((prev) => !prev)}
        onKeyDown={handleTriggerKeyDown}
      >
        <span className="ui-select__value">{selectedOption?.label ?? 'Select…'}</span>
        {chevronIcon}
      </button>

      {open && (
        <div
          id={listboxId}
          ref={listboxRef}
          role="listbox"
          aria-labelledby={labelId}
          className={`ui-select__popover ui-select__popover--${placement} ui-select__popover--${align}`}
        >
          {options.map((option, index) => {
            const isSelected = option.value === value
            const isHighlighted = index === highlightedIndex
            return (
              <button
                key={option.value}
                type="button"
                role="option"
                aria-selected={isSelected}
                className={`ui-select__option${isSelected ? ' is-selected' : ''}${isHighlighted ? ' is-highlighted' : ''}`}
                onMouseEnter={() => setHighlightedIndex(index)}
                onClick={() => {
                  onChange(option.value)
                  setOpen(false)
                  triggerRef.current?.focus()
                }}
              >
                <span>{option.label}</span>
                {isSelected && checkIcon}
              </button>
            )
          })}
        </div>
      )}
    </div>
  )
}
