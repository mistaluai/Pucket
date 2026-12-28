export function PromptLabelBadge({
  label,
  version,
}: {
  label: string
  version: number
}) {
  const isProduction = label === 'production'
  const isCandidate = label === 'candidate' || label === 'staging'
  const toneClass = isProduction
    ? 'prompt-label-badge--production'
    : isCandidate
      ? 'prompt-label-badge--candidate'
      : 'prompt-label-badge--neutral'

  return (
    <span className={`prompt-label-badge ${toneClass}`} translate="no">
      <span className="prompt-label-badge__name">{label}</span>
      <span className="prompt-label-badge__version">v{version}</span>
    </span>
  )
}
