import { useEffect, useMemo, useState } from 'react'
import { SelectMenu } from '../../../components/ui/SelectMenu'
import type { SelectOption } from '../../../components/ui/SelectMenu'
import { ToggleSwitch } from '../../../components/ui/ToggleSwitch'
import { ApiError } from '../../../lib/api/client'
import { useAuth } from '../../auth/AuthContext'
import { readSessionToken } from '../../auth/sessionStorage'
import { formatDateTime, formatFullDateTime } from '../../projects/utils'
import { promptApi } from '../api/promptApi'
import type { PromptComparisonResponse, PromptVersionSummary } from '../api/promptApi'

type PromptComparePanelProps = {
  projectId: string
  promptName: string
  versions: PromptVersionSummary[]
  labels: Record<string, number>
  baseRef: string
  targetRef: string
  onBaseChange: (ref: string) => void
  onTargetChange: (ref: string) => void
  onSwapRefs: () => void
}

const swapIcon = (
  <svg
    width="15"
    height="15"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    strokeWidth="1.8"
    strokeLinecap="round"
    strokeLinejoin="round"
    aria-hidden="true"
  >
    <path d="M7 16V4m0 0-4 4m4-4 4 4M17 8v12m0 0 4-4m-4 4-4-4" />
  </svg>
)

function formatJsonValue(value: unknown): string {
  try {
    return JSON.stringify(value)
  } catch {
    return String(value)
  }
}

export function PromptComparePanel({
  projectId,
  promptName,
  versions,
  labels,
  baseRef,
  targetRef,
  onBaseChange,
  onTargetChange,
  onSwapRefs,
}: PromptComparePanelProps) {
  const { logout } = useAuth()
  const [comparison, setComparison] = useState<PromptComparisonResponse | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [retryTick, setRetryTick] = useState(0)
  const [changesOnly, setChangesOnly] = useState(false)
  const [copiedDiff, setCopiedDiff] = useState(false)

  const refOptions = useMemo<SelectOption[]>(() => {
    const latestNum = versions.reduce(
      (max, v) => Math.max(max, v.version_number),
      0,
    )
    const opts: SelectOption[] = [
      { value: 'latest', label: latestNum > 0 ? `latest (v${latestNum})` : 'latest' },
    ]
    const labelEntries = Object.entries(labels).sort(([a], [b]) => a.localeCompare(b))
    for (const [labelName, ver] of labelEntries) {
      opts.push({ value: labelName, label: `${labelName} (v${ver})` })
    }
    for (const v of versions) {
      const summary = v.change_summary?.trim()
      const truncated =
        summary && summary.length > 36 ? `${summary.slice(0, 35)}…` : summary
      const meta = truncated
        ? `${formatDateTime(v.created_at)} · ${truncated}`
        : formatDateTime(v.created_at)
      opts.push({
        value: String(v.version_number),
        label: `v${v.version_number} · ${meta}`,
      })
    }
    return opts
  }, [versions, labels])

  useEffect(() => {
    if (!baseRef || !targetRef) return
    const token = readSessionToken()
    if (!token) {
      setIsLoading(false)
      return
    }

    const controller = new AbortController()
    setIsLoading(true)
    setError(null)

    promptApi
      .compareVersions(projectId, promptName, baseRef, targetRef, token, controller.signal)
      .then(
        (res) => {
          setComparison(res)
          setIsLoading(false)
        },
        (err: unknown) => {
          if (err instanceof DOMException && err.name === 'AbortError') return
          if (err instanceof ApiError) {
            if (err.status === 401) {
              logout()
              return
            }
            setError(err.message)
          } else {
            setError('Could not compare prompt versions. Check your connection and try again.')
          }
          setIsLoading(false)
        },
      )

    return () => controller.abort()
  }, [projectId, promptName, baseRef, targetRef, retryTick, logout])

  const addedConfigEntries = comparison ? Object.entries(comparison.config_diff.added) : []
  const removedConfigEntries = comparison ? Object.entries(comparison.config_diff.removed) : []
  const changedConfigEntries = comparison ? Object.entries(comparison.config_diff.changed) : []

  const visibleDiffLines = useMemo(() => {
    if (!comparison) return []
    if (!changesOnly) return comparison.template_diff.lines
    return comparison.template_diff.lines.filter((line) => line.type !== 'unchanged')
  }, [comparison, changesOnly])

  async function handleCopyDiff() {
    if (!comparison) return
    const text =
      comparison.template_diff.unified_diff ||
      comparison.template_diff.lines
        .map((line) => {
          const prefix = line.type === 'added' ? '+' : line.type === 'removed' ? '-' : ' '
          return `${prefix}${line.content}`
        })
        .join('\n')
    try {
      await navigator.clipboard.writeText(text)
      setCopiedDiff(true)
      window.setTimeout(() => setCopiedDiff(false), 2000)
    } catch {
      // Clipboard unavailable.
    }
  }

  return (
    <div className="prompt-compare">
      <div className="prompt-compare__controls">
        <SelectMenu
          label="Base"
          value={baseRef}
          options={refOptions}
          onChange={onBaseChange}
        />
        <button
          type="button"
          className="shell-icon-button prompt-compare__swap"
          aria-label="Swap base and target versions"
          title="Swap base and target versions"
          onClick={onSwapRefs}
        >
          {swapIcon}
        </button>
        <SelectMenu
          label="Target"
          value={targetRef}
          options={refOptions}
          onChange={onTargetChange}
        />
        <ToggleSwitch
          label="Changes only"
          checked={changesOnly}
          onChange={setChangesOnly}
        />
      </div>

      {isLoading ? (
        <div className="projects-skeleton" aria-busy="true" aria-label="Loading comparison">
          <div className="projects-skeleton__row" />
          <div className="projects-skeleton__row" />
          <div className="projects-skeleton__row" />
        </div>
      ) : error ? (
        <div className="shell-empty-state" role="alert">
          <h2>Comparison unavailable</h2>
          <p>{error}</p>
          <button
            type="button"
            className="secondary-button empty-state-action"
            onClick={() => setRetryTick((t) => t + 1)}
          >
            Retry
          </button>
        </div>
      ) : comparison ? (
        <div className="prompt-compare__results">
          <div className="prompt-compare__summary">
            <div className="prompt-compare__versions">
              <span>
                Base: <strong translate="no">v{comparison.base.version_number}</strong>{' '}
                <span title={formatFullDateTime(comparison.base.created_at)}>
                  ({formatDateTime(comparison.base.created_at)})
                </span>
              </span>
              <span>
                Target: <strong translate="no">v{comparison.target.version_number}</strong>{' '}
                <span title={formatFullDateTime(comparison.target.created_at)}>
                  ({formatDateTime(comparison.target.created_at)})
                </span>
              </span>
            </div>
            <div className="prompt-compare__stats tabular-nums">
              <span className="diff-stat diff-stat--added">
                +{comparison.template_diff.added_lines}{' '}
                {comparison.template_diff.added_lines === 1 ? 'addition' : 'additions'}
              </span>
              <span className="diff-stat diff-stat--removed">
                -{comparison.template_diff.removed_lines}{' '}
                {comparison.template_diff.removed_lines === 1 ? 'deletion' : 'deletions'}
              </span>
              <span className="diff-stat diff-stat--unchanged">
                {comparison.template_diff.unchanged_lines} unchanged
              </span>
              {comparison.template_diff.whitespace_only_changes && (
                <span className="prompt-archived-badge">Whitespace only</span>
              )}
            </div>
          </div>

          <section className="prompt-compare__section" aria-label="Template diff">
            <div className="prompt-compare__section-header">
              <h2 className="prompt-compare__section-title">Template diff</h2>
              {comparison.template_diff.has_changes && (
                <button
                  type="button"
                  className="secondary-button secondary-button--sm"
                  onClick={() => void handleCopyDiff()}
                >
                  {copiedDiff ? 'Copied diff' : 'Copy unified diff'}
                </button>
              )}
            </div>
            {!comparison.template_diff.has_changes ? (
              <p className="field-hint">No template differences between these versions.</p>
            ) : (
              <div className="prompt-diff-box" role="region" aria-label="Template line diff">
                {visibleDiffLines.map((line, index) => (
                  <div
                    key={`${index}-${line.type}`}
                    className={`prompt-diff-line prompt-diff-line--${line.type}`}
                  >
                    <span className="prompt-diff-line__num tabular-nums">
                      {line.base_line ?? ''}
                    </span>
                    <span className="prompt-diff-line__num tabular-nums">
                      {line.target_line ?? ''}
                    </span>
                    <span className="prompt-diff-line__marker" aria-hidden="true">
                      {line.type === 'added' ? '+' : line.type === 'removed' ? '−' : ' '}
                    </span>
                    <span className="prompt-diff-line__content">{line.content || ' '}</span>
                  </div>
                ))}
              </div>
            )}
          </section>

          <section className="prompt-compare__section" aria-label="Configuration diff">
            <h2 className="prompt-compare__section-title">Configuration changes</h2>
            {!comparison.config_diff.has_changes ? (
              <p className="field-hint">No configuration changes between these versions.</p>
            ) : (
              <div className="prompt-config-diff">
                {addedConfigEntries.map(([key, val]) => (
                  <div key={`add-${key}`} className="prompt-config-diff__row is-added">
                    <span className="prompt-config-diff__badge">Added</span>
                    <code translate="no">{key}</code>
                    <code className="prompt-config-diff__val">{formatJsonValue(val)}</code>
                  </div>
                ))}
                {removedConfigEntries.map(([key, val]) => (
                  <div key={`rem-${key}`} className="prompt-config-diff__row is-removed">
                    <span className="prompt-config-diff__badge">Removed</span>
                    <code translate="no">{key}</code>
                    <code className="prompt-config-diff__val">{formatJsonValue(val)}</code>
                  </div>
                ))}
                {changedConfigEntries.map(([key, change]) => (
                  <div key={`chg-${key}`} className="prompt-config-diff__row is-changed">
                    <span className="prompt-config-diff__badge">Changed</span>
                    <code translate="no">{key}</code>
                    <code className="prompt-config-diff__val">
                      {formatJsonValue(change.base)} → {formatJsonValue(change.target)}
                    </code>
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
      ) : null}
    </div>
  )
}
