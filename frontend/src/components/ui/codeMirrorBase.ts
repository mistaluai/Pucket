import { HighlightStyle } from '@codemirror/language'
import { EditorView } from '@codemirror/view'
import { tags } from '@lezer/highlight'

export const pucketHighlightStyle = HighlightStyle.define([
  { tag: tags.heading, color: 'var(--cm-heading)', fontWeight: '600' },
  { tag: tags.strong, color: 'var(--strong-foreground)', fontWeight: '600' },
  { tag: tags.emphasis, color: 'var(--cm-emphasis)', fontStyle: 'italic' },
  { tag: tags.strikethrough, textDecoration: 'line-through', color: 'var(--muted-foreground)' },
  { tag: tags.link, color: 'var(--cm-link)', textDecoration: 'underline' },
  { tag: tags.url, color: 'var(--cm-url)' },
  {
    tag: tags.monospace,
    color: 'var(--cm-code)',
    backgroundColor: 'var(--surface-secondary)',
    borderRadius: '3px',
  },
  { tag: tags.quote, color: 'var(--cm-quote)', fontStyle: 'italic' },
  { tag: tags.list, color: 'var(--cm-marker)', fontWeight: '600' },
  {
    tag: [tags.processingInstruction, tags.meta, tags.contentSeparator],
    color: 'var(--cm-marker)',
  },
  { tag: tags.keyword, color: 'var(--cm-keyword)', fontWeight: '500' },
  { tag: [tags.string, tags.special(tags.string)], color: 'var(--cm-string)' },
  { tag: [tags.number, tags.bool, tags.null], color: 'var(--cm-number)' },
  { tag: [tags.propertyName, tags.attributeName], color: 'var(--cm-property)' },
  { tag: [tags.punctuation, tags.brace, tags.squareBracket], color: 'var(--cm-marker)' },
  { tag: tags.comment, color: 'var(--muted-foreground)', fontStyle: 'italic' },
])

export const pucketEditorTheme = EditorView.theme({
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
  '.cm-matchingBracket': {
    backgroundColor: 'var(--brand-soft)',
    color: 'var(--brand)',
    outline: '1px solid color-mix(in srgb, var(--brand) 45%, transparent)',
    borderRadius: '2px',
  },
  '.cm-selectionBackground, &.cm-focused .cm-selectionBackground, ::selection': {
    backgroundColor: 'color-mix(in srgb, var(--brand) 26%, transparent)',
  },
  '.cm-placeholder': {
    color: 'var(--muted)',
  },
})
