import { useCallback, useMemo, useRef } from 'react'
import type { KeyboardEvent as ReactKeyboardEvent, RefObject } from 'react'

export type FallbackCodeTextareaProps = {
  id: string
  name: string
  value: string
  onChange: (value: string) => void
  placeholder?: string
  disabled?: boolean
  invalid?: boolean
  rows?: number
  textareaRef?: RefObject<HTMLTextAreaElement | null>
}

export function FallbackCodeTextarea({
  id,
  name,
  value,
  onChange,
  placeholder,
  disabled = false,
  invalid = false,
  rows = 16,
  textareaRef,
}: FallbackCodeTextareaProps) {
  const internalRef = useRef<HTMLTextAreaElement>(null)
  const gutterRef = useRef<HTMLDivElement>(null)
  const resolvedRef = textareaRef ?? internalRef

  const lineCount = useMemo(() => {
    if (!value) return 1
    return value.split('\n').length
  }, [value])

  const lineNumbers = useMemo(
    () => Array.from({ length: lineCount }, (_, index) => index + 1),
    [lineCount],
  )

  const syncScroll = useCallback(() => {
    const el = resolvedRef.current
    if (!el || !gutterRef.current) return
    gutterRef.current.scrollTop = el.scrollTop
  }, [resolvedRef])

  const handleKeyDown = useCallback(
    (event: ReactKeyboardEvent<HTMLTextAreaElement>) => {
      if (event.key === 'Tab' && !event.shiftKey) {
        event.preventDefault()
        const el = event.currentTarget
        const start = el.selectionStart
        const end = el.selectionEnd
        const nextValue = `${value.slice(0, start)}  ${value.slice(end)}`
        onChange(nextValue)
        requestAnimationFrame(() => {
          el.selectionStart = start + 2
          el.selectionEnd = start + 2
        })
      } else if (event.key === 'Escape') {
        event.currentTarget.blur()
      }
    },
    [value, onChange],
  )

  return (
    <div className="code-editor__surface">
      <div className="code-editor__gutter" ref={gutterRef} aria-hidden="true">
        {lineNumbers.map((num) => (
          <span key={num} className="code-editor__line-num tabular-nums">
            {num}
          </span>
        ))}
      </div>
      <textarea
        id={id}
        ref={resolvedRef}
        name={name}
        rows={rows}
        spellCheck={false}
        autoComplete="off"
        autoCapitalize="off"
        autoCorrect="off"
        value={value}
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={handleKeyDown}
        onScroll={syncScroll}
        placeholder={placeholder}
        aria-invalid={invalid}
        disabled={disabled}
        className="code-editor__textarea"
      />
    </div>
  )
}
