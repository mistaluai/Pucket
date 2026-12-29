import { Suspense, lazy } from 'react'
import type { RefObject } from 'react'
import { FallbackCodeTextarea } from './FallbackCodeTextarea'

const LazyJsonCodeMirror = lazy(() =>
  import('./JsonCodeMirror').then((m) => ({ default: m.JsonCodeMirror })),
)

const isJsdom =
  typeof navigator !== 'undefined' && navigator.userAgent.toLowerCase().includes('jsdom')

export type JsonEditorProps = {
  id: string
  name: string
  value: string
  onChange: (value: string) => void
  ariaLabel?: string
  placeholder?: string
  disabled?: boolean
  invalid?: boolean
  rows?: number
  compact?: boolean
  textareaRef?: RefObject<HTMLTextAreaElement | null>
}

/**
 * Reusable JSON editor powered by lazy-loaded CodeMirror 6 with syntax highlighting,
 * bracket matching, and a native textarea fallback for SSR/loading/test environments.
 */
export function JsonEditor({
  id,
  name,
  value,
  onChange,
  ariaLabel = 'JSON editor',
  placeholder = '{}',
  disabled = false,
  invalid = false,
  rows = 7,
  compact = false,
  textareaRef,
}: JsonEditorProps) {
  const fallback = (
    <FallbackCodeTextarea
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
      className={`code-editor code-editor--json${compact ? ' code-editor--compact' : ''}${invalid ? ' is-invalid' : ''}${disabled ? ' is-disabled' : ''}`}
    >
      {isJsdom ? (
        fallback
      ) : (
        <Suspense fallback={fallback}>
          <LazyJsonCodeMirror
            id={id}
            ariaLabel={ariaLabel}
            value={value}
            onChange={onChange}
            placeholder={placeholder}
            disabled={disabled}
            invalid={invalid}
            textareaRef={textareaRef}
          />
        </Suspense>
      )}
    </div>
  )
}
