import { Fragment } from 'react'
import type { ReactNode } from 'react'

function renderInlineMarkdown(text: string, keyPrefix: string): ReactNode[] {
  // Match {{var}}, `code`, **bold**, *italic*, [label](url)
  const tokenRegex =
    /(\{\{\s*[a-zA-Z0-9_.-]+\s*\}\}|`[^`]+`|\*\*[^*]+\*\*|\*[^*]+\*|\[[^\]]+\]\([^)]+\))/g
  const parts = text.split(tokenRegex)

  return parts.map((part, index) => {
    const key = `${keyPrefix}-${index}`
    if (/^\{\{\s*[a-zA-Z0-9_.-]+\s*\}\}$/.test(part)) {
      return (
        <code key={key} className="code-editor__token-var" translate="no">
          {part}
        </code>
      )
    }
    if (part.startsWith('`') && part.endsWith('`') && part.length >= 2) {
      return (
        <code key={key} className="md-preview__inline-code">
          {part.slice(1, -1)}
        </code>
      )
    }
    if (part.startsWith('**') && part.endsWith('**') && part.length >= 4) {
      return <strong key={key}>{renderInlineMarkdown(part.slice(2, -2), key)}</strong>
    }
    if (part.startsWith('*') && part.endsWith('*') && part.length >= 2) {
      return <em key={key}>{renderInlineMarkdown(part.slice(1, -1), key)}</em>
    }
    const linkMatch = part.match(/^\[([^\]]+)\]\(([^)]+)\)$/)
    if (linkMatch) {
      const [, label, rawHref] = linkMatch
      const safeHref = /^https?:\/\//i.test(rawHref) ? rawHref : undefined
      return safeHref ? (
        <a key={key} href={safeHref} target="_blank" rel="noreferrer noopener">
          {label}
        </a>
      ) : (
        <Fragment key={key}>{label}</Fragment>
      )
    }
    return <Fragment key={key}>{part}</Fragment>
  })
}

export function MarkdownPreview({ content }: { content: string }) {
  if (!content.trim()) {
    return (
      <div className="md-preview md-preview--empty">
        <p>Nothing to preview yet. Switch to Write to author your prompt template.</p>
      </div>
    )
  }

  const lines = content.replace(/\r\n/g, '\n').split('\n')
  const blocks: ReactNode[] = []
  let i = 0

  while (i < lines.length) {
    const line = lines[i]

    // Fenced code block
    if (line.trimStart().startsWith('```')) {
      const lang = line.trimStart().slice(3).trim()
      const codeLines: string[] = []
      i += 1
      while (i < lines.length && !lines[i].trimStart().startsWith('```')) {
        codeLines.push(lines[i])
        i += 1
      }
      i += 1 // skip closing ```
      blocks.push(
        <pre key={`code-${i}`} className="md-preview__code-block">
          {lang && <span className="md-preview__code-lang">{lang}</span>}
          <code>{codeLines.join('\n')}</code>
        </pre>,
      )
      continue
    }

    // Blank line
    if (!line.trim()) {
      i += 1
      continue
    }

    // Horizontal rule
    if (/^\s*([-*_])\1{2,}\s*$/.test(line)) {
      blocks.push(<hr key={`hr-${i}`} className="md-preview__hr" />)
      i += 1
      continue
    }

    // Headings
    const headingMatch = line.match(/^(#{1,4})\s+(.+)$/)
    if (headingMatch) {
      const level = headingMatch[1].length
      const text = headingMatch[2]
      const Tag = `h${level}` as 'h1' | 'h2' | 'h3' | 'h4'
      blocks.push(
        <Tag key={`h-${i}`} className={`md-preview__h${level}`}>
          {renderInlineMarkdown(text, `h-${i}`)}
        </Tag>,
      )
      i += 1
      continue
    }

    // Blockquote
    if (line.trimStart().startsWith('> ')) {
      const quoteLines: string[] = []
      while (i < lines.length && lines[i].trimStart().startsWith('> ')) {
        quoteLines.push(lines[i].trimStart().slice(2))
        i += 1
      }
      blocks.push(
        <blockquote key={`bq-${i}`} className="md-preview__blockquote">
          {quoteLines.map((qLine, idx) => (
            <p key={idx}>{renderInlineMarkdown(qLine, `bq-${i}-${idx}`)}</p>
          ))}
        </blockquote>,
      )
      continue
    }

    // Unordered list
    if (/^\s*[-*]\s+/.test(line)) {
      const items: string[] = []
      while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) {
        items.push(lines[i].replace(/^\s*[-*]\s+/, ''))
        i += 1
      }
      blocks.push(
        <ul key={`ul-${i}`} className="md-preview__list">
          {items.map((item, idx) => (
            <li key={idx}>{renderInlineMarkdown(item, `ul-${i}-${idx}`)}</li>
          ))}
        </ul>,
      )
      continue
    }

    // Ordered list
    if (/^\s*\d+\.\s+/.test(line)) {
      const items: string[] = []
      while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) {
        items.push(lines[i].replace(/^\s*\d+\.\s+/, ''))
        i += 1
      }
      blocks.push(
        <ol key={`ol-${i}`} className="md-preview__list">
          {items.map((item, idx) => (
            <li key={idx}>{renderInlineMarkdown(item, `ol-${i}-${idx}`)}</li>
          ))}
        </ol>,
      )
      continue
    }

    // Paragraph
    const paraLines: string[] = []
    while (
      i < lines.length &&
      lines[i].trim() !== '' &&
      !lines[i].trimStart().startsWith('```') &&
      !/^(#{1,4})\s+/.test(lines[i]) &&
      !lines[i].trimStart().startsWith('> ') &&
      !/^\s*[-*]\s+/.test(lines[i]) &&
      !/^\s*\d+\.\s+/.test(lines[i])
    ) {
      paraLines.push(lines[i])
      i += 1
    }
    blocks.push(
      <p key={`p-${i}`} className="md-preview__p">
        {renderInlineMarkdown(paraLines.join(' '), `p-${i}`)}
      </p>,
    )
  }

  return <div className="md-preview">{blocks}</div>
}
