import { useId, useMemo, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { SelectMenu } from '../../../components/ui/SelectMenu'
import type { SelectOption } from '../../../components/ui/SelectMenu'
import { ApiError } from '../../../lib/api/client'
import { useAuth } from '../../auth/AuthContext'
import { readSessionToken } from '../../auth/sessionStorage'
import { formatDateTime } from '../../projects/utils'
import { promptApi } from '../api/promptApi'
import type { PromptVersionSummary } from '../api/promptApi'
import { SLUG_MAX_LENGTH, validateLabelName } from '../utils'
import { PromptLabelBadge } from './PromptLabelBadge'

type PromptLabelsPanelProps = {
  projectId: string
  promptName: string
  labels: Record<string, number>
  versions: PromptVersionSummary[]
  latestVersion: number
  onLabelsChanged: (nextLabels: Record<string, number>) => void
}

const PRESET_LABELS = ['production', 'candidate', 'staging'] as const

export function PromptLabelsPanel({
  projectId,
  promptName,
  labels,
  versions,
  latestVersion,
  onLabelsChanged,
}: PromptLabelsPanelProps) {
  const { logout } = useAuth()
  const labelInputId = useId()
  const labelHintId = useId()
  const labelInputRef = useRef<HTMLInputElement>(null)

  const [labelName, setLabelName] = useState('')
  const [selectedVersion, setSelectedVersion] = useState(String(latestVersion))
  const [fieldError, setFieldError] = useState('')
  const [actionError, setActionError] = useState('')
  const [statusMessage, setStatusMessage] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [updatingLabel, setUpdatingLabel] = useState<string | null>(null)
  const [removingLabel, setRemovingLabel] = useState<string | null>(null)
  const [pendingProductionAction, setPendingProductionAction] = useState<
    | { type: 'reassign'; versionNumber: number }
    | { type: 'remove' }
    | null
  >(null)

  const versionOptions = useMemo<SelectOption[]>(() => {
    if (versions.length > 0) {
      return versions.map((ver) => {
        const prefix =
          ver.version_number === latestVersion
            ? `v${ver.version_number} (latest)`
            : `v${ver.version_number}`
        const summary = ver.change_summary?.trim()
        const truncated =
          summary && summary.length > 32 ? `${summary.slice(0, 31)}…` : summary
        const meta = truncated
          ? `${formatDateTime(ver.created_at)} · ${truncated}`
          : formatDateTime(ver.created_at)
        return {
          value: String(ver.version_number),
          label: `${prefix} · ${meta}`,
        }
      })
    }
    return Array.from({ length: latestVersion }, (_, idx) => {
      const num = latestVersion - idx
      return {
        value: String(num),
        label: num === latestVersion ? `v${num} (latest)` : `v${num}`,
      }
    })
  }, [versions, latestVersion])

  const labelEntries = useMemo(
    () =>
      Object.entries(labels).sort(([a], [b]) => {
        if (a === 'production') return -1
        if (b === 'production') return 1
        return a.localeCompare(b)
      }),
    [labels],
  )

  const availablePresets = useMemo(
    () => PRESET_LABELS.filter((preset) => !(preset in labels)),
    [labels],
  )

  async function handleAssign(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (isSubmitting) return

    setActionError('')
    setStatusMessage('')
    const error = validateLabelName(labelName)
    if (error) {
      setFieldError(error)
      labelInputRef.current?.focus()
      return
    }

    const versionNumber = Number.parseInt(selectedVersion, 10)
    if (!Number.isFinite(versionNumber) || versionNumber < 1) {
      setFieldError('Select a valid target version.')
      return
    }

    const token = readSessionToken()
    if (!token) {
      logout()
      return
    }

    const cleanLabel = labelName.trim()
    setFieldError('')
    setIsSubmitting(true)
    try {
      await promptApi.assignLabel(
        projectId,
        promptName,
        cleanLabel,
        { version_number: versionNumber },
        token,
      )
      const nextLabels = { ...labels, [cleanLabel]: versionNumber }
      onLabelsChanged(nextLabels)
      setLabelName('')
      setStatusMessage(`Assigned "${cleanLabel}" to v${versionNumber}.`)
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        if (err.status === 401) {
          logout()
          return
        }
        setActionError(err.message)
      } else {
        setActionError('Could not assign label. Check your connection and try again.')
      }
    } finally {
      setIsSubmitting(false)
    }
  }

  async function executeReassign(targetLabel: string, versionNumber: number) {
    if (updatingLabel) return

    const token = readSessionToken()
    if (!token) {
      logout()
      return
    }

    setActionError('')
    setStatusMessage('')
    setUpdatingLabel(targetLabel)
    try {
      await promptApi.assignLabel(
        projectId,
        promptName,
        targetLabel,
        { version_number: versionNumber },
        token,
      )
      onLabelsChanged({ ...labels, [targetLabel]: versionNumber })
      setStatusMessage(`Updated "${targetLabel}" to v${versionNumber}.`)
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        if (err.status === 401) {
          logout()
          return
        }
        setActionError(err.message)
      } else {
        setActionError('Could not update label. Check your connection and try again.')
      }
    } finally {
      setUpdatingLabel(null)
    }
  }

  function handleReassign(targetLabel: string, nextVersionStr: string) {
    const versionNumber = Number.parseInt(nextVersionStr, 10)
    if (!Number.isFinite(versionNumber) || updatingLabel) return
    if (targetLabel === 'production' && labels[targetLabel] !== versionNumber) {
      setPendingProductionAction({ type: 'reassign', versionNumber })
      return
    }
    void executeReassign(targetLabel, versionNumber)
  }

  async function executeRemove(targetLabel: string) {
    if (removingLabel) return
    const token = readSessionToken()
    if (!token) {
      logout()
      return
    }

    setActionError('')
    setStatusMessage('')
    setRemovingLabel(targetLabel)
    try {
      await promptApi.deleteLabel(projectId, promptName, targetLabel, token)
      const nextLabels = { ...labels }
      delete nextLabels[targetLabel]
      onLabelsChanged(nextLabels)
      setStatusMessage(`Removed label "${targetLabel}".`)
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        if (err.status === 401) {
          logout()
          return
        }
        setActionError(err.message)
      } else {
        setActionError('Could not remove label. Check your connection and try again.')
      }
    } finally {
      setRemovingLabel(null)
    }
  }

  function handleRemove(targetLabel: string) {
    if (removingLabel) return
    if (targetLabel === 'production') {
      setPendingProductionAction({ type: 'remove' })
      return
    }
    void executeRemove(targetLabel)
  }

  return (
    <div className="prompt-labels-tab">
      {actionError && (
        <p className="form-error" role="alert">
          {actionError}
        </p>
      )}
      {statusMessage && (
        <p className="form-success" role="status" aria-live="polite">
          {statusMessage}
        </p>
      )}

      <section className="prompt-labels-card" aria-label="Assign label">
        <div className="prompt-labels-card__header">
          <h2>Assign label</h2>
          <p>
            Labels are version references. Assigning an existing label to another version moves the
            reference.
          </p>
        </div>

        <form className="prompt-labels-assign-form" onSubmit={handleAssign} noValidate>
          <div className="prompt-labels-assign-row">
            <div className="field-group prompt-labels-assign-form__name">
              <label htmlFor={labelInputId}>Label name</label>
              <input
                id={labelInputId}
                ref={labelInputRef}
                name="tab-label-name"
                type="text"
                autoComplete="off"
                spellCheck={false}
                maxLength={SLUG_MAX_LENGTH}
                value={labelName}
                onChange={(event) => {
                  setLabelName(event.target.value)
                  if (fieldError) setFieldError('')
                }}
                placeholder="production…"
                aria-describedby={labelHintId}
                aria-invalid={Boolean(fieldError)}
                disabled={isSubmitting}
                className="mono-input"
              />
            </div>

            <div className="prompt-labels-assign-form__version">
              <SelectMenu
                label="Target version"
                value={selectedVersion}
                options={versionOptions}
                onChange={setSelectedVersion}
                disabled={isSubmitting}
              />
            </div>

            <button
              type="submit"
              className="primary-button projects-create-btn"
              disabled={isSubmitting}
            >
              {isSubmitting ? 'Assigning…' : 'Assign label'}
            </button>
          </div>

          <p id={labelHintId} className="field-hint">
            Lowercase slug; cannot be &ldquo;latest&rdquo; or numeric-only.
          </p>
          {availablePresets.length > 0 && (
            <div className="prompt-label-presets" aria-label="Preset label suggestions">
              <span className="prompt-label-presets__label">Presets:</span>
              {availablePresets.map((preset) => (
                <button
                  key={preset}
                  type="button"
                  className="prompts-clear-inline mono-input"
                  translate="no"
                  disabled={isSubmitting}
                  onClick={() => {
                    setLabelName(preset)
                    if (fieldError) setFieldError('')
                    labelInputRef.current?.focus()
                  }}
                >
                  {preset}
                </button>
              ))}
            </div>
          )}
          {fieldError && (
            <p className="field-error" role="alert">
              {fieldError}
            </p>
          )}
        </form>
      </section>

      <section className="prompt-labels-card" aria-label="Active labels">
        <div className="prompt-labels-card__header">
          <h2>Active labels ({labelEntries.length})</h2>
          <p>Reassign a label to another version or remove it when no longer needed.</p>
        </div>

        {pendingProductionAction && (
          <div className="prompts-warning-banner" role="alert">
            <p>
              {pendingProductionAction.type === 'remove'
                ? 'Remove the "production" label? Consumers resolving "production" will no longer match a version.'
                : `Move the "production" label from v${labels.production} to v${pendingProductionAction.versionNumber}?`}
            </p>
            <div className="prompt-save-banner__actions">
              <button
                type="button"
                className="secondary-button secondary-button--sm"
                onClick={() => setPendingProductionAction(null)}
              >
                Cancel
              </button>
              <button
                type="button"
                className={
                  pendingProductionAction.type === 'remove'
                    ? 'danger-button secondary-button--sm'
                    : 'primary-button secondary-button--sm'
                }
                onClick={() => {
                  const action = pendingProductionAction
                  setPendingProductionAction(null)
                  if (action.type === 'remove') {
                    void executeRemove('production')
                  } else {
                    void executeReassign('production', action.versionNumber)
                  }
                }}
              >
                {pendingProductionAction.type === 'remove'
                  ? 'Confirm removal'
                  : `Move to v${pendingProductionAction.versionNumber}`}
              </button>
            </div>
          </div>
        )}

        {labelEntries.length === 0 ? (
          <p className="field-hint">No labels are currently assigned to this prompt.</p>
        ) : (
          <div className="prompts-table-scroll">
            <table className="projects-table prompts-table prompt-versions-table">
              <thead>
                <tr>
                  <th scope="col">Label</th>
                  <th scope="col">Target version</th>
                  <th scope="col">Status</th>
                  <th scope="col" className="projects-table__actions-col">
                    Actions
                  </th>
                </tr>
              </thead>
              <tbody>
                {labelEntries.map(([key, version]) => {
                  const busy = updatingLabel === key || removingLabel === key
                  const isLatest = version === latestVersion
                  return (
                    <tr key={key}>
                      <td data-label="Label">
                        <PromptLabelBadge label={key} version={version} />
                      </td>
                      <td data-label="Target version">
                        <SelectMenu
                          label={`Version for ${key}`}
                          value={String(version)}
                          options={versionOptions}
                          onChange={(nextVer) => handleReassign(key, nextVer)}
                          disabled={busy}
                          compact
                        />
                      </td>
                      <td data-label="Status">
                        {isLatest ? (
                          <span className="prompt-archived-badge">Latest</span>
                        ) : (
                          <span className="prompts-muted">Historical</span>
                        )}
                      </td>
                      <td className="projects-table__actions-col">
                        <button
                          type="button"
                          className="secondary-button secondary-button--sm"
                          onClick={() => handleRemove(key)}
                          disabled={busy}
                          aria-label={`Remove label ${key}`}
                        >
                          {removingLabel === key ? 'Removing…' : 'Remove'}
                        </button>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  )
}
