import { useEffect, useRef } from 'react'
import type { RefObject } from 'react'
import { defaultKeymap, history, historyKeymap, indentWithTab } from '@codemirror/commands'
import { bracketMatching, syntaxHighlighting } from '@codemirror/language'
import { Compartment, EditorState } from '@codemirror/state'
import type { Extension } from '@codemirror/state'
import {
  EditorView,
  drawSelection,
  keymap,
  lineNumbers,
  placeholder as cmPlaceholder,
} from '@codemirror/view'
import { pucketEditorTheme, pucketHighlightStyle } from './codeMirrorBase'

export type BaseCodeMirrorProps = {
  id: string
  ariaLabel: string
  value: string
  onChange: (value: string) => void
  placeholder?: string
  disabled?: boolean
  invalid?: boolean
  textareaRef?: RefObject<HTMLTextAreaElement | null>
  extensions: Extension[]
  hostClassName?: string
}

export function BaseCodeMirror({
  id,
  ariaLabel,
  value,
  onChange,
  placeholder = '',
  disabled = false,
  invalid = false,
  textareaRef,
  extensions,
  hostClassName = 'code-editor__cm-host',
}: BaseCodeMirrorProps) {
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
        bracketMatching(),
        EditorView.lineWrapping,
        syntaxHighlighting(pucketHighlightStyle),
        pucketEditorTheme,
        ...extensions,
        keymap.of([...defaultKeymap, ...historyKeymap, indentWithTab]),
        editableCompartment.current.of(EditorView.editable.of(!disabled)),
        readOnlyCompartment.current.of(EditorState.readOnly.of(disabled)),
        placeholderCompartment.current.of(cmPlaceholder(placeholder)),
        attrsCompartment.current.of(
          EditorView.contentAttributes.of({
            id,
            'aria-label': ariaLabel,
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
          'aria-label': ariaLabel,
          'aria-invalid': String(invalid),
          spellcheck: 'false',
        }),
      ),
    })
  }, [id, ariaLabel, invalid])

  return <div ref={hostRef} className={hostClassName} />
}
