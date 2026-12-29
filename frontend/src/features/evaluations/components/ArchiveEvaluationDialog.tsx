import { useEffect, useId, useRef, useState } from 'react'
import { ApiError } from '../../../lib/api/client'
import { useAuth } from '../../auth/AuthContext'
import { readSessionToken } from '../../auth/sessionStorage'
import { evaluationApi } from '../api/evaluationApi'
import type { EvaluationSchema } from '../api/evaluationApi'
import { ModalCloseButton } from './ModalCloseButton'

type ArchiveEvaluationDialogProps = {
  projectId: string
  schema: EvaluationSchema | null
  onClose: () => void
  onArchived: (schemaId: string, archivedAt: string) => void
}

export function ArchiveEvaluationDialog({
  projectId,
  schema,
  onClose,
  onArchived,
}: ArchiveEvaluationDialogProps) {
  const { logout } = useAuth()
  const titleId = useId()
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [error, setError] = useState('')
  const previousFocusRef = useRef<HTMLElement | null>(null)

  useEffect(() => {
    if (!schema) return
    previousFocusRef.current = document.activeElement as HTMLElement | null
    setIsSubmitting(false)
    setError('')
    return () => {
      previousFocusRef.current?.focus?.()
    }
  }, [schema])

  useEffect(() => {
    if (!schema) return
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !isSubmitting) {
        onClose()
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [schema, isSubmitting, onClose])

  if (!schema) return null

  async function handleConfirm() {
    if (!schema || isSubmitting) return
    const token = readSessionToken()
    if (!token) {
      logout()
      return
    }
    setIsSubmitting(true)
    setError('')
    try {
      const result = await evaluationApi.archiveSchema(projectId, schema.id, token)
      onClose()
      onArchived(schema.id, result.archived_at)
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        if (err.status === 401) {
          logout()
          return
        }
        setError(err.message)
      } else {
        setError('Unable to archive evaluation schema. Try again.')
      }
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <div
      className="modal-backdrop"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && !isSubmitting) {
          onClose()
        }
      }}
    >
      <section
        className="modal-dialog modal-dialog--compact"
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
      >
        <div className="modal-dialog__header">
          <div>
            <h2 id={titleId}>Archive evaluation schema</h2>
            <p>
              Archive <span className="font-mono">{schema.name}</span>? Historical runs
              recorded with this schema will remain intact, and you can restore it later,
              but new runs cannot reference it while archived.
            </p>
          </div>
          <ModalCloseButton disabled={isSubmitting} onClick={onClose} />
        </div>

        <div className="modal-dialog__form">
          {error && (
            <div className="projects-error-banner" role="alert">
              <span>{error}</span>
            </div>
          )}

          <div className="modal-dialog__actions">
            <button
              type="button"
              className="secondary-button"
              disabled={isSubmitting}
              onClick={onClose}
            >
              Cancel
            </button>
            <button
              type="button"
              className="danger-button"
              disabled={isSubmitting}
              onClick={handleConfirm}
            >
              {isSubmitting ? 'Archiving…' : 'Archive schema'}
            </button>
          </div>
        </div>
      </section>
    </div>
  )
}
