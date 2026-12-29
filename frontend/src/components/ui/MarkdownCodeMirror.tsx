import { useEffect, useRef } from 'react'
import type { RefObject } from 'react'
import { defaultKeymap, history, historyKeymap, indentWithTab } from '@codemirror/commands'
import { markdown, markdownLanguage } from '@codemirror/lang-markdown'
import { HighlightStyle, syntaxHighlighting } from '@codemirror/language'
import { languages } from '@codemirror/language-data'
import { Compartment, EditorState } from '@codemirror/state'
import {
  Decoration,
  EditorView,
  MatchDecorator,
  ViewPlugin,
  drawSelection,
  keymap,
  lineNumbers,
  placeholder as cmPlaceholder,
} from '@codemirror/view'
import type { DecorationSet, ViewUpdate } from '@codemirror/view'
import { tags } from '@lezer/highlight'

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

const pucketMarkdownHighlight = HighlightStyle.define([
  { tag: tags.heading, color: 'var(--cm-heading)', fontWeight: '600' },
  { tag: tags.strong, color: 'var(--strong-foreground)', fontWeight: '600' },
  { tag: tags.emphasis, color: 'var(--cm-emphasis)', fontStyle: 'italic' },
  { tag: tags.strikethrough, textDecoration: 'line-through', color: 'var(--muted-foreground)' },
  { tag: tags.link, color: 'var(--cm-link)', textDecoration: 'underline' },
  { tag: tags.url, color: 'var(--cm-url)' },
  { tag: tags.monospace, color: 'var(--cm-code)', backgroundColor: 'var(--surface-secondary)', borderRadius: '3px' },
  { tag: tags.quote, color: 'var(--cm-quote)', fontStyle: 'italic' },
  { tag: tags.list, color: 'var(--cm-marker)', fontWeight: '600' },
  { tag: [tags.processingInstruction, tags.meta, tags.contentSeparator], color: 'var(--cm-marker)' },
  { tag: tags.keyword, color: 'var(--cm-keyword)', fontWeight: '500' },
  { tag: [tags.string, tags.special(tags.string)], color: 'var(--cm-string)' },
  { tag: [tags.number, tags.bool, tags.null], color: 'var(--cm-number)' },
  { tag: [tags.propertyName, tags.attributeName], color: 'var(--cm-property)' },
  { tag: tags.comment, color: 'var(--muted-foreground)', fontStyle: 'italic' },
])

const pucketEditorTheme = EditorView.theme({
  '&': {
    height: '100%',
    backgroundColor: 'var(--surface)',
    color: 'var(--foreground)',
    fontFamily: 'var(--font-mono)',
    fontSize: '13px',
  },
  '&.cm-focused': {
    outline: 'none',
  },
  '.cm-scroller': {
    overflow: 'auto',
    fontFamily: 'var(--font-mono)',
    lineHeight: '1.6',
    overscrollBehavior: 'contain',
  },
  '.cm-content': {
    padding: 'var(--space-3) var(--space-4)',
    caretColor: 'var(--strong-foreground)',
  },
  '.cm-gutters': {
    backgroundColor: 'var(--surface-secondary)',
    color: 'var(--muted)',
    borderRight: '1px solid var(--border)',
    minWidth: '44px',
  },
  '.cm-lineNumbers .cm-gutterElement': {
    padding: '0 var(--space-2)',
    fontSize: '13px',
    fontVariantNumeric: 'tabular-nums',
  },
  '.cm-activeLine': {
    backgroundColor: 'color-mix(in srgb, var(--surface-secondary) 55%, transparent)',
  },
  '.cm-activeLineGutter': {
    backgroundColor: 'var(--surface-secondary)',
    color: 'var(--foreground)',
  },
  '.cm-selectionBackground, &.cm-focused .cm-selectionBackground, ::selection': {
    backgroundColor: 'color-mix(in srgb, var(--brand) 26%, transparent)',
  },
  '.cm-placeholder': {
    color: 'var(--muted)',
  },
})

export function MarkdownCodeMirror({
  id,
  value,
  onChange,
  placeholder = '',
  disabled = false,
  invalid = false,
  textareaRef,
}: MarkdownCodeMirrorProps) {
  const hostRef = useRef<HTMLDivElement>(null)
  const viewRef = useRef<EditorView | null>(null)
  const onChangeRef = useRef(onChange)
  onChangeRef.current = onChange

  const editableCompartment = useRef(new Compartment())
  const readOnlyCompartment = useRef(new Compartment())
  const placeholderCompartment = useRef(new Compartment())
  const attrsCompartment = useRef(new Compartment())

  useEffect(() => {
    const host = hostRef.current
    if (!host) return

    const state = EditorState.create({
      doc: value,
      extensions: [
        lineNumbers(),
        history(),
        drawSelection(),
        EditorView.lineWrapping,
        markdown({ base: markdownLanguage, codeLanguages: languages }),
        syntaxHighlighting(pucketMarkdownHighlight),
        templateVarPlugin,
        pucketEditorTheme,
        keymap.of([...defaultKeymap, ...historyKeymap, indentWithTab]),
        editableCompartment.current.of(EditorView.editable.of(!disabled)),
        readOnlyCompartment.current.of(EditorState.readOnly.of(disabled)),
        placeholderCompartment.current.of(cmPlaceholder(placeholder)),
        attrsCompartment.current.of(
          EditorView.contentAttributes.of({
            id,
            'aria-label': 'Prompt template',
            'aria-invalid': String(invalid),
            spellcheck: 'false',
          }),
        ),
        EditorView.updateListener.of((update) => {
          if (update.docChanged) {
            onChangeRef.current(update.state.doc.toString())
          }
        }),
      ],
    })

    const view = new EditorView({ state, parent: host })
    viewRef.current = view

    if (textareaRef) {
      const focusShim = {
        focus: () => view.focus(),
      } as unknown as HTMLTextAreaElement
      ;(textareaRef as { current: HTMLTextAreaElement | null }).current = focusShim
    }

    return () => {
      if (textareaRef) {
        ;(textareaRef as { current: HTMLTextAreaElement | null }).current = null
      }
      view.destroy()
      viewRef.current = null
    }
    // Mount once; prop updates are synchronized via compartments/effects below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // Sync external value changes (e.g. version switch, reset, initial load).
  useEffect(() => {
    const view = viewRef.current
    if (!view) return
    const current = view.state.doc.toString()
    if (current !== value) {
      view.dispatch({
        changes: { from: 0, to: current.length, insert: value },
      })
    }
  }, [value])

  useEffect(() => {
    const view = viewRef.current
    if (!view) return
    view.dispatch({
      effects: [
        editableCompartment.current.reconfigure(EditorView.editable.of(!disabled)),
        readOnlyCompartment.current.reconfigure(EditorState.readOnly.of(disabled)),
      ],
    })
  }, [disabled])

  useEffect(() => {
    const view = viewRef.current
    if (!view) return
    view.dispatch({
      effects: placeholderCompartment.current.reconfigure(cmPlaceholder(placeholder)),
    })
  }, [placeholder])

  useEffect(() => {
    const view = viewRef.current
    if (!view) return
    view.dispatch({
      effects: attrsCompartment.current.reconfigure(
        EditorView.contentAttributes.of({
          id,
          'aria-label': 'Prompt template',
          'aria-invalid': String(invalid),
          spellcheck: 'false',
        }),
      ),
    })
  }, [id, invalid])

  return <div ref={hostRef} className="code-editor__cm-host" />
}
