import { useEffect, useId, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { ApiError } from '../../../lib/api/client'
import { useProjectsActions } from '../ProjectsContext'
import type { Project } from '../api/projectApi'
import {
  PROJECT_DESCRIPTION_MAX_LENGTH,
  PROJECT_NAME_MAX_LENGTH,
  navigate,
  projectPath,
  validateProjectDescription,
  validateProjectName,
} from '../utils'

type CreateProjectDialogProps = {
  open: boolean
  onClose: () => void
  onCreated?: (project: Project) => void
}

const closeIcon = (
  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="m6 6 12 12M18 6 6 18" />
  </svg>
)

export function CreateProjectDialog({ open, onClose, onCreated }: CreateProjectDialogProps) {
  const { createProject } = useProjectsActions()
  const titleId = useId()
  const nameId = useId()
  const descId = useId()
  const nameRef = useRef<HTMLInputElement>(null)
  const descRef = useRef<HTMLTextAreaElement>(null)

  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [fieldErrors, setFieldErrors] = useState<{ name?: string; description?: string }>({})
  const [submitError, setSubmitError] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)

  useEffect(() => {
    if (!open) return
    setName('')
    setDescription('')
    setFieldErrors({})
    setSubmitError('')
    setIsSubmitting(false)
    if (window.matchMedia('(min-width: 768px)').matches) {
      nameRef.current?.focus()
    }
  }, [open])

  useEffect(() => {
    if (!open) return
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !isSubmitting) {
        onClose()
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [open, isSubmitting, onClose])

  if (!open) return null

  function validate(): { name?: string; description?: string } {
    const errors: { name?: string; description?: string } = {}
    const nameError = validateProjectName(name)
    if (nameError) errors.name = nameError
    const descError = validateProjectDescription(description)
    if (descError) errors.description = descError
    setFieldErrors(errors)
    return errors
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (isSubmitting) return

    setSubmitError('')
    const errors = validate()
    if (Object.keys(errors).length > 0) {
      if (errors.name) nameRef.current?.focus()
      else descRef.current?.focus()
      return
    }

    setIsSubmitting(true)
    try {
      const trimmedDesc = description.trim()
      const created = await createProject({
        name: name.trim(),
        description: trimmedDesc ? trimmedDesc : null,
      })
      onClose()
      if (onCreated) {
        onCreated(created)
      } else {
        navigate(projectPath(created.id, 'overview'))
      }
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setSubmitError(err.message)
      } else {
        setSubmitError('Could not create project. Check your connection and try again.')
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
      <section className="modal-dialog" role="dialog" aria-modal="true" aria-labelledby={titleId}>
        <div className="modal-dialog__header">
          <div>
            <h2 id={titleId}>Create project</h2>
            <p>Organize prompts, experiments, runs, and evaluations in a dedicated workspace.</p>
          </div>
          <button
            type="button"
            className="shell-icon-button"
            aria-label="Close dialog"
            onClick={onClose}
            disabled={isSubmitting}
          >
            {closeIcon}
          </button>
        </div>

        <form className="modal-dialog__form" onSubmit={handleSubmit} noValidate>
          {submitError && (
            <p className="form-error" role="alert">
              {submitError}
            </p>
          )}

          <div className="field-group">
            <label htmlFor={nameId}>Project name</label>
            <input
              id={nameId}
              ref={nameRef}
              name="project-name"
              type="text"
              autoComplete="off"
              maxLength={PROJECT_NAME_MAX_LENGTH}
              value={name}
              onChange={(event) => {
                setName(event.target.value)
                if (fieldErrors.name) setFieldErrors((prev) => ({ ...prev, name: undefined }))
              }}
              placeholder="Customer Support Bot…"
              aria-invalid={Boolean(fieldErrors.name)}
              aria-describedby={fieldErrors.name ? `${nameId}-error` : `${nameId}-hint`}
              disabled={isSubmitting}
            />
            {fieldErrors.name ? (
              <p id={`${nameId}-error`} className="field-error" role="alert">
                {fieldErrors.name}
              </p>
            ) : (
              <p id={`${nameId}-hint`} className="field-hint">
                Up to {PROJECT_NAME_MAX_LENGTH} characters.
              </p>
            )}
          </div>

          <div className="field-group">
            <label htmlFor={descId}>
              Description <span className="optional-label">(optional)</span>
            </label>
            <textarea
              id={descId}
              ref={descRef}
              name="project-description"
              rows={3}
              autoComplete="off"
              maxLength={PROJECT_DESCRIPTION_MAX_LENGTH}
              value={description}
              onChange={(event) => {
                setDescription(event.target.value)
                if (fieldErrors.description) {
                  setFieldErrors((prev) => ({ ...prev, description: undefined }))
                }
              }}
              placeholder="Summarize what this project evaluates or ships…"
              aria-invalid={Boolean(fieldErrors.description)}
              aria-describedby={fieldErrors.description ? `${descId}-error` : `${descId}-hint`}
              disabled={isSubmitting}
            />
            {fieldErrors.description ? (
              <p id={`${descId}-error`} className="field-error" role="alert">
                {fieldErrors.description}
              </p>
            ) : (
              <p id={`${descId}-hint`} className="field-hint tabular-nums">
                {description.length}/{PROJECT_DESCRIPTION_MAX_LENGTH} characters
              </p>
            )}
          </div>

          <div className="modal-dialog__footer">
            <button
              type="button"
              className="secondary-button"
              onClick={onClose}
              disabled={isSubmitting}
            >
              Cancel
            </button>
            <button type="submit" className="primary-button" disabled={isSubmitting}>
              {isSubmitting ? 'Creating…' : 'Create project'}
            </button>
          </div>
        </form>
      </section>
    </div>
  )
}
