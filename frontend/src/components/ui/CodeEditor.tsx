import { Suspense, lazy, useCallback, useMemo, useRef, useState } from 'react'
import type { KeyboardEvent as ReactKeyboardEvent, RefObject } from 'react'
import { MarkdownPreview } from './MarkdownPreview'

const LazyMarkdownCodeMirror = lazy(() =>
  import('./MarkdownCodeMirror').then((m) => ({ default: m.MarkdownCodeMirror })),
)

const isJsdom =
  typeof navigator !== 'undefined' && navigator.userAgent.toLowerCase().includes('jsdom')

type CodeEditorProps = {
  id: string
  name: string
  value: string
  onChange: (value: string) => void
  placeholder?: string
  disabled?: boolean
  invalid?: boolean
  rows?: number
  compact?: boolean
  textareaRef?: RefObject<HTMLTextAreaElement | null>
}

function FallbackTextarea({
  id,
  name,
  value,
  onChange,
  placeholder,
  disabled,
  invalid,
  rows,
  textareaRef,
}: Omit<CodeEditorProps, 'compact'>) {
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

export function CodeEditor({
  id,
  name,
  value,
  onChange,
  placeholder,
  disabled = false,
  invalid = false,
  rows = 16,
  compact = false,
  textareaRef,
}: CodeEditorProps) {
  const [mode, setMode] = useState<'write' | 'preview'>('write')

  const fallback = (
    <FallbackTextarea
      id={id}
      name={name}
      value={value}
      onChange={onChange}
      placeholder={placeholder}
      disabled={disabled}
      invalid={invalid}
      rows={rows}
      textareaRef={textareaRef}
    />
  )

  return (
    <div
      className={`code-editor${compact ? ' code-editor--compact' : ''}${invalid ? ' is-invalid' : ''}${disabled ? ' is-disabled' : ''}`}
    >
      <div className="code-editor__toolbar">
        <div className="code-editor__tabs" role="tablist" aria-label="Template editor mode">
          <button
            type="button"
            role="tab"
            aria-selected={mode === 'write'}
            className={`code-editor__tab${mode === 'write' ? ' is-active' : ''}`}
            onClick={() => setMode('write')}
          >
            Write
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === 'preview'}
            className={`code-editor__tab${mode === 'preview' ? ' is-active' : ''}`}
            onClick={() => setMode('preview')}
          >
            Preview
          </button>
        </div>
        <span className="code-editor__badge">Markdown</span>
      </div>

      {mode === 'write' ? (
        isJsdom ? (
          fallback
        ) : (
          <Suspense fallback={fallback}>
            <LazyMarkdownCodeMirror
              id={id}
              value={value}
              onChange={onChange}
              placeholder={placeholder}
              disabled={disabled}
              invalid={invalid}
              textareaRef={textareaRef}
            />
          </Suspense>
        )
      ) : (
        <div className="code-editor__preview-wrap">
          <MarkdownPreview content={value} />
        </div>
      )}
    </div>
  )
}
