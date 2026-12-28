import { useEffect, useId, useState } from 'react'
import { ApiError } from '../../../lib/api/client'
import { useAuth } from '../../auth/AuthContext'
import { readSessionToken } from '../../auth/sessionStorage'
import { promptApi } from '../api/promptApi'
import type { PromptSummary } from '../api/promptApi'

type ArchivePromptDialogProps = {
  projectId: string
  prompt: PromptSummary | null
  onClose: () => void
  onArchived: (promptName: string) => void
  onManageLabels?: (prompt: PromptSummary) => void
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

export function ArchivePromptDialog({
  projectId,
  prompt,
  onClose,
  onArchived,
  onManageLabels,
}: ArchivePromptDialogProps) {
  const { logout } = useAuth()
  const titleId = useId()
  const [error, setError] = useState('')
  const [isArchiving, setIsArchiving] = useState(false)

  useEffect(() => {
    setError('')
    setIsArchiving(false)
  }, [prompt])

  useEffect(() => {
    if (!prompt) return
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !isArchiving) {
        onClose()
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [prompt, isArchiving, onClose])

  if (!prompt) return null

  const activeLabelNames = Object.keys(prompt.labels)
  const hasActiveLabels = activeLabelNames.length > 0

  async function handleConfirm() {
    if (!prompt || isArchiving) return
    const token = readSessionToken()
    if (!token) {
      logout()
      return
    }

    setError('')
    setIsArchiving(true)
    try {
      await promptApi.archive(projectId, prompt.name, token)
      onClose()
      onArchived(prompt.name)
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        if (err.status === 401) {
          logout()
          return
        }
        setError(err.message)
      } else {
        setError('Could not archive prompt. Check your connection and try again.')
      }
    } finally {
      setIsArchiving(false)
    }
  }

  return (
    <div
      className="modal-backdrop"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && !isArchiving) {
          onClose()
        }
      }}
    >
      <section className="modal-dialog" role="dialog" aria-modal="true" aria-labelledby={titleId}>
        <div className="modal-dialog__header">
          <div>
            <h2 id={titleId}>Archive prompt</h2>
            <p>
              Archive <code translate="no">{prompt.name}</code> and hide it from the active prompts
              list.
            </p>
          </div>
          <button
            type="button"
            className="shell-icon-button"
            aria-label="Close dialog"
            onClick={onClose}
            disabled={isArchiving}
          >
            {closeIcon}
          </button>
        </div>

        <div className="modal-dialog__form">
          {hasActiveLabels && (
            <div className="prompts-warning-banner" role="status">
              <p>
                This prompt has active labels ({activeLabelNames.join(', ')}). Remove all active
                labels before archiving.
              </p>
              {onManageLabels && (
                <button
                  type="button"
                  className="secondary-button secondary-button--sm"
                  onClick={() => {
                    onClose()
                    onManageLabels(prompt)
                  }}
                >
                  Manage labels
                </button>
              )}
            </div>
          )}

          {error && (
            <p className="form-error" role="alert">
              {error}
            </p>
          )}

          <div className="modal-dialog__actions">
            <button
              type="button"
              className="secondary-button"
              onClick={onClose}
              disabled={isArchiving}
            >
              Cancel
            </button>
            <button
              type="button"
              className="danger-button"
              onClick={handleConfirm}
              disabled={isArchiving || hasActiveLabels}
            >
              {isArchiving ? 'Archiving…' : 'Archive prompt'}
            </button>
          </div>
        </div>
      </section>
    </div>
  )
}
