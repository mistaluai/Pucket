import { useEffect, useId, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { ApiError } from '../../../lib/api/client'
import { useAuth } from '../../auth/AuthContext'
import { readSessionToken } from '../../auth/sessionStorage'
import { promptApi } from '../api/promptApi'
import type { PromptSummary } from '../api/promptApi'
import { SLUG_MAX_LENGTH, validateLabelName } from '../utils'
import { PromptLabelBadge } from './PromptLabelBadge'

type ManageLabelsDialogProps = {
  projectId: string
  prompt: PromptSummary | null
  onClose: () => void
  onLabelsChanged: (promptName: string, nextLabels: Record<string, number>) => void
}

const closeIcon = (
  <svg
    width="16"
    height="16"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    strokeWidth="1.8"
    strokeLinecap="round"
    strokeLinejoin="round"
    aria-hidden="true"
  >
    <path d="m6 6 12 12M18 6 6 18" />
  </svg>
)

export function ManageLabelsDialog({
  projectId,
  prompt,
  onClose,
  onLabelsChanged,
}: ManageLabelsDialogProps) {
  const { logout } = useAuth()
  const titleId = useId()
  const labelInputId = useId()
  const versionInputId = useId()
  const labelInputRef = useRef<HTMLInputElement>(null)

  const [labels, setLabels] = useState<Record<string, number>>({})
  const [labelName, setLabelName] = useState('')
  const [versionNumber, setVersionNumber] = useState('1')
  const [fieldError, setFieldError] = useState('')
  const [actionError, setActionError] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [removingLabel, setRemovingLabel] = useState<string | null>(null)

  useEffect(() => {
    if (!prompt) return
    setLabels(prompt.labels)
    setLabelName('')
    setVersionNumber(String(prompt.latest_version))
    setFieldError('')
    setActionError('')
    setIsSubmitting(false)
    setRemovingLabel(null)
    if (window.matchMedia('(min-width: 768px)').matches) {
      labelInputRef.current?.focus()
    }
  }, [prompt])

  useEffect(() => {
    if (!prompt) return
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !isSubmitting && !removingLabel) {
        onClose()
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [prompt, isSubmitting, removingLabel, onClose])

  if (!prompt) return null

  const entries = Object.entries(labels).sort(([a], [b]) => a.localeCompare(b))

  async function handleAssign(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!prompt || isSubmitting) return

    setActionError('')
    const labelError = validateLabelName(labelName)
    if (labelError) {
      setFieldError(labelError)
      labelInputRef.current?.focus()
      return
    }

    const parsedVersion = Number.parseInt(versionNumber, 10)
    if (
      !Number.isFinite(parsedVersion) ||
      parsedVersion < 1 ||
      parsedVersion > prompt.latest_version
    ) {
      setFieldError(`Version must be between 1 and ${prompt.latest_version}.`)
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
        prompt.name,
        cleanLabel,
        { version_number: parsedVersion },
        token,
      )
      const nextLabels = { ...labels, [cleanLabel]: parsedVersion }
      setLabels(nextLabels)
      setLabelName('')
      onLabelsChanged(prompt.name, nextLabels)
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

  async function handleDelete(targetLabel: string) {
    if (!prompt || removingLabel) return
    const token = readSessionToken()
    if (!token) {
      logout()
      return
    }

    setActionError('')
    setRemovingLabel(targetLabel)
    try {
      await promptApi.deleteLabel(projectId, prompt.name, targetLabel, token)
      const nextLabels = { ...labels }
      delete nextLabels[targetLabel]
      setLabels(nextLabels)
      onLabelsChanged(prompt.name, nextLabels)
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

  return (
    <div
      className="modal-backdrop"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && !isSubmitting && !removingLabel) {
          onClose()
        }
      }}
    >
      <section className="modal-dialog" role="dialog" aria-modal="true" aria-labelledby={titleId}>
        <div className="modal-dialog__header">
          <div>
            <h2 id={titleId}>Manage labels</h2>
            <p>
              Assign or remove labels for <code translate="no">{prompt.name}</code>.
            </p>
          </div>
          <button
            type="button"
            className="shell-icon-button"
            aria-label="Close dialog"
            onClick={onClose}
            disabled={isSubmitting || Boolean(removingLabel)}
          >
            {closeIcon}
          </button>
        </div>

        <div className="modal-dialog__form">
          {actionError && (
            <p className="form-error" role="alert">
              {actionError}
            </p>
          )}

          <div className="prompts-labels-section">
            <span className="prompts-labels-section__title">Active labels</span>
            {entries.length === 0 ? (
              <p className="field-hint">No labels assigned to this prompt.</p>
            ) : (
              <ul className="prompts-labels-list">
                {entries.map(([key, version]) => (
                  <li key={key} className="prompts-labels-list__item">
                    <PromptLabelBadge label={key} version={version} />
                    <button
                      type="button"
                      className="secondary-button secondary-button--sm"
                      onClick={() => handleDelete(key)}
                      disabled={Boolean(removingLabel) || isSubmitting}
                      aria-label={`Remove label ${key}`}
                    >
                      {removingLabel === key ? 'Removing…' : 'Remove'}
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <form className="prompts-label-form" onSubmit={handleAssign} noValidate>
            <div className="prompts-label-form__row">
              <div className="field-group">
                <label htmlFor={labelInputId}>Label name</label>
                <input
                  id={labelInputId}
                  ref={labelInputRef}
                  name="label-name"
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
                  disabled={isSubmitting}
                  className="mono-input"
                />
              </div>
              <div className="field-group prompts-label-form__version">
                <label htmlFor={versionInputId}>Version</label>
                <input
                  id={versionInputId}
                  name="version-number"
                  type="number"
                  min={1}
                  max={prompt.latest_version}
                  value={versionNumber}
                  onChange={(event) => {
                    setVersionNumber(event.target.value)
                    if (fieldError) setFieldError('')
                  }}
                  disabled={isSubmitting}
                />
              </div>
            </div>
            {fieldError && (
              <p className="field-error" role="alert">
                {fieldError}
              </p>
            )}
            <div className="modal-dialog__actions">
              <button
                type="button"
                className="secondary-button"
                onClick={onClose}
                disabled={isSubmitting || Boolean(removingLabel)}
              >
                Done
              </button>
              <button type="submit" className="primary-button" disabled={isSubmitting}>
                {isSubmitting ? 'Saving…' : 'Assign label'}
              </button>
            </div>
          </form>
        </div>
      </section>
    </div>
  )
}
