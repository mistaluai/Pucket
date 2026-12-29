import type { RefObject } from 'react'
import { json } from '@codemirror/lang-json'
import { BaseCodeMirror } from './BaseCodeMirror'

type JsonCodeMirrorProps = {
  id: string
  ariaLabel: string
  value: string
  onChange: (value: string) => void
  placeholder?: string
  disabled?: boolean
  invalid?: boolean
  textareaRef?: RefObject<HTMLTextAreaElement | null>
}

const jsonExtensions = [json()]

export function JsonCodeMirror({
  id,
  ariaLabel,
  value,
  onChange,
  placeholder = '',
  disabled = false,
  invalid = false,
  textareaRef,
}: JsonCodeMirrorProps) {
  return (
    <BaseCodeMirror
      id={id}
      ariaLabel={ariaLabel}
      value={value}
      onChange={onChange}
      placeholder={placeholder}
      disabled={disabled}
      invalid={invalid}
      textareaRef={textareaRef}
      extensions={jsonExtensions}
      hostClassName="code-editor__cm-host code-editor__cm-host--json"
    />
  )
}
