import { Suspense, lazy, useState } from 'react'
import type { RefObject } from 'react'
import { FallbackCodeTextarea } from './FallbackCodeTextarea'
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
