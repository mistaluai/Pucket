import type { RefObject } from 'react'
import { markdown, markdownLanguage } from '@codemirror/lang-markdown'
import { languages } from '@codemirror/language-data'
import { Decoration, EditorView, MatchDecorator, ViewPlugin } from '@codemirror/view'
import type { DecorationSet, ViewUpdate } from '@codemirror/view'
import { BaseCodeMirror } from './BaseCodeMirror'

type MarkdownCodeMirrorProps = {
  id: string
  value: string
  onChange: (value: string) => void
  placeholder?: string
  disabled?: boolean
  invalid?: boolean
  textareaRef?: RefObject<HTMLTextAreaElement | null>
}

const templateVarMatcher = new MatchDecorator({
  regexp: /\{\{\s*[a-zA-Z0-9_.-]+\s*\}\}/g,
  decoration: Decoration.mark({ class: 'cm-template-var' }),
})

const templateVarPlugin = ViewPlugin.fromClass(
  class {
    decorations: DecorationSet
    constructor(view: EditorView) {
      this.decorations = templateVarMatcher.createDeco(view)
    }
    update(update: ViewUpdate) {
      this.decorations = templateVarMatcher.updateDeco(update, this.decorations)
    }
  },
  {
    decorations: (plugin) => plugin.decorations,
  },
)

const markdownExtensions = [
  markdown({ base: markdownLanguage, codeLanguages: languages }),
  templateVarPlugin,
]

export function MarkdownCodeMirror({
  id,
  value,
  onChange,
  placeholder = '',
  disabled = false,
  invalid = false,
  textareaRef,
}: MarkdownCodeMirrorProps) {
  return (
    <BaseCodeMirror
      id={id}
      ariaLabel="Prompt template"
      value={value}
      onChange={onChange}
      placeholder={placeholder}
      disabled={disabled}
      invalid={invalid}
      textareaRef={textareaRef}
      extensions={markdownExtensions}
    />
  )
}
