import { useEffect, useId, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { CodeEditor } from '../../../components/ui/CodeEditor'
import { JsonEditor } from '../../../components/ui/JsonEditor'
import { ApiError } from '../../../lib/api/client'
import { useAuth } from '../../auth/AuthContext'
import { readSessionToken } from '../../auth/sessionStorage'
import { promptApi } from '../api/promptApi'
import type { PromptDetail } from '../api/promptApi'
import {
  SLUG_MAX_LENGTH,
  parseAndValidateConfigJson,
  parseAndValidateLabels,
  toPromptSlug,
  validatePromptName,
  validatePromptTemplate,
} from '../utils'

type CreatePromptDialogProps = {
  projectId: string
  open: boolean
  onClose: () => void
  onCreated: (prompt: PromptDetail) => void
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

type FieldErrors = {
  name?: string
  template?: string
  labels?: string
  config?: string
}

export function CreatePromptDialog({
  projectId,
  open,
  onClose,
  onCreated,
}: CreatePromptDialogProps) {
  const { logout } = useAuth()
  const titleId = useId()
  const nameId = useId()
  const nameHintId = useId()
  const templateId = useId()
  const labelsId = useId()
  const labelsHintId = useId()
  const configId = useId()

  const nameRef = useRef<HTMLInputElement>(null)
  const templateRef = useRef<HTMLTextAreaElement>(null)
  const labelsRef = useRef<HTMLInputElement>(null)
  const configRef = useRef<HTMLTextAreaElement>(null)

  const [name, setName] = useState('')
  const [template, setTemplate] = useState('')
  const [labelsInput, setLabelsInput] = useState('')
  const [configInput, setConfigInput] = useState('')
  const [showConfig, setShowConfig] = useState(false)
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({})
  const [submitError, setSubmitError] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)

  useEffect(() => {
    if (!open) return
    setName('')
    setTemplate('')
    setLabelsInput('')
    setConfigInput('')
    setShowConfig(false)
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

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (isSubmitting) return

    setSubmitError('')
    const errors: FieldErrors = {}
    const nameError = validatePromptName(name)
    if (nameError) errors.name = nameError

    const templateError = validatePromptTemplate(template)
    if (templateError) errors.template = templateError

    const parsedLabels = parseAndValidateLabels(labelsInput)
    if (parsedLabels.error) errors.labels = parsedLabels.error

    const parsedConfig = parseAndValidateConfigJson(configInput)
    if (parsedConfig.error) errors.config = parsedConfig.error

    setFieldErrors(errors)
    if (Object.keys(errors).length > 0) {
      if (errors.name) nameRef.current?.focus()
      else if (errors.template) templateRef.current?.focus()
      else if (errors.labels) labelsRef.current?.focus()
      else if (errors.config) {
        setShowConfig(true)
        configRef.current?.focus()
      }
      return
    }

    const token = readSessionToken()
    if (!token) {
      logout()
      return
    }

    setIsSubmitting(true)
    try {
      const created = await promptApi.create(
        projectId,
        {
          name: name.trim(),
          template,
          config: parsedConfig.config,
          labels: parsedLabels.labels,
        },
        token,
      )
      onClose()
      onCreated(created)
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        if (err.status === 401) {
          logout()
          return
        }
        setSubmitError(err.message)
      } else {
        setSubmitError('Could not create prompt. Check your connection and try again.')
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
        className="modal-dialog modal-dialog--wide"
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
      >
        <div className="modal-dialog__header">
          <div>
            <h2 id={titleId}>New prompt</h2>
            <p>Create a prompt with its initial version (v1).</p>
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
            <label htmlFor={nameId}>Prompt name</label>
            <input
              id={nameId}
              ref={nameRef}
              name="prompt-name"
              type="text"
              autoComplete="off"
              spellCheck={false}
              maxLength={SLUG_MAX_LENGTH}
              value={name}
              onChange={(event) => {
                setName(event.target.value)
                if (fieldErrors.name) setFieldErrors((prev) => ({ ...prev, name: undefined }))
              }}
              placeholder="code-reviewer…"
              aria-describedby={nameHintId}
              aria-invalid={Boolean(fieldErrors.name)}
              disabled={isSubmitting}
              className="mono-input"
            />
            <p id={nameHintId} className="field-hint">
              Slug identifier using lowercase letters, numbers, and hyphens.
            </p>
            {(() => {
              const nameInvalid = Boolean(name.trim()) && Boolean(validatePromptName(name))
              const suggested = nameInvalid ? toPromptSlug(name) : ''
              if (!suggested || validatePromptName(suggested) !== null) return null
              return (
                <div className="prompts-slug-suggestion">
                  <button
                    type="button"
                    className="prompts-clear-inline"
                    onClick={() => {
                      setName(suggested)
                      setFieldErrors((prev) => ({ ...prev, name: undefined }))
                    }}
                    disabled={isSubmitting}
                  >
                    Use <code translate="no">{suggested}</code>
                  </button>
                </div>
              )
            })()}
            {fieldErrors.name && (
              <p className="field-error" role="alert">
                {fieldErrors.name}
              </p>
            )}
          </div>

          <div className="field-group">
            <label htmlFor={templateId}>Initial template</label>
            <CodeEditor
              id={templateId}
              textareaRef={templateRef}
              name="prompt-template"
              rows={7}
              compact
              value={template}
              onChange={(nextValue) => {
                setTemplate(nextValue)
                if (fieldErrors.template) {
                  setFieldErrors((prev) => ({ ...prev, template: undefined }))
                }
              }}
              placeholder="Review this pull request diff: {{diff}}…"
              invalid={Boolean(fieldErrors.template)}
              disabled={isSubmitting}
            />
            {fieldErrors.template && (
              <p className="field-error" role="alert">
                {fieldErrors.template}
              </p>
            )}
          </div>

          <div className="field-group">
            <label htmlFor={labelsId}>
              Labels <span className="optional-label">(optional)</span>
            </label>
            <input
              id={labelsId}
              ref={labelsRef}
              name="prompt-labels"
              type="text"
              autoComplete="off"
              spellCheck={false}
              value={labelsInput}
              onChange={(event) => {
                setLabelsInput(event.target.value)
                if (fieldErrors.labels) setFieldErrors((prev) => ({ ...prev, labels: undefined }))
              }}
              placeholder="candidate, staging…"
              aria-describedby={labelsHintId}
              aria-invalid={Boolean(fieldErrors.labels)}
              disabled={isSubmitting}
            />
            <p id={labelsHintId} className="field-hint">
              Comma-separated slugs assigned to v1. Cannot use &ldquo;latest&rdquo; or numbers only.
            </p>
            {fieldErrors.labels && (
              <p className="field-error" role="alert">
                {fieldErrors.labels}
              </p>
            )}
          </div>

          <div className="prompts-config-toggle">
            <button
              type="button"
              className="secondary-button secondary-button--sm"
              onClick={() => setShowConfig((prev) => !prev)}
              disabled={isSubmitting}
              aria-expanded={showConfig}
            >
              {showConfig ? 'Hide configuration JSON' : 'Add configuration JSON (optional)'}
            </button>
          </div>

          {showConfig && (
            <div className="field-group">
              <label htmlFor={configId}>
                Configuration JSON <span className="optional-label">(optional)</span>
              </label>
              <JsonEditor
                id={configId}
                textareaRef={configRef}
                name="prompt-config"
                ariaLabel="Configuration JSON"
                rows={4}
                compact
                value={configInput}
                onChange={(nextValue) => {
                  setConfigInput(nextValue)
                  if (fieldErrors.config) {
                    setFieldErrors((prev) => ({ ...prev, config: undefined }))
                  }
                }}
                placeholder='{"model": "gpt-4o", "temperature": 0.2}…'
                invalid={Boolean(fieldErrors.config)}
                disabled={isSubmitting}
              />
              {fieldErrors.config && (
                <p className="field-error" role="alert">
                  {fieldErrors.config}
                </p>
              )}
            </div>
          )}

          <div className="modal-dialog__actions">
            <button
              type="button"
              className="secondary-button"
              onClick={onClose}
              disabled={isSubmitting}
            >
              Cancel
            </button>
            <button type="submit" className="primary-button" disabled={isSubmitting}>
              {isSubmitting ? 'Creating…' : 'Create prompt'}
            </button>
          </div>
        </form>
      </section>
    </div>
  )
}
