export function PromptLabelBadge({
  label,
  version,
  active = false,
  onClick,
}: {
  label: string
  version: number
  active?: boolean
  onClick?: () => void
}) {
  const isProduction = label === 'production'
  const isCandidate = label === 'candidate' || label === 'staging'
  const toneClass = isProduction
    ? 'prompt-label-badge--production'
    : isCandidate
      ? 'prompt-label-badge--candidate'
      : 'prompt-label-badge--neutral'

  const className = `prompt-label-badge ${toneClass}${onClick ? ' is-interactive' : ''}${active ? ' is-active' : ''}`

  if (onClick) {
    return (
      <button
        type="button"
        className={className}
        translate="no"
        aria-pressed={active}
        title={active ? `Clear "${label}" filter` : `Filter by "${label}"`}
        onClick={(event) => {
          event.stopPropagation()
          onClick()
        }}
      >
        <span className="prompt-label-badge__name">{label}</span>
        <span className="prompt-label-badge__version">v{version}</span>
      </button>
    )
  }

  return (
    <span className={className} translate="no">
      <span className="prompt-label-badge__name">{label}</span>
      <span className="prompt-label-badge__version">v{version}</span>
    </span>
  )
}
