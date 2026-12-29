import { useEffect, useId, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { JsonEditor } from '../../../components/ui/JsonEditor'
import { ApiError } from '../../../lib/api/client'
import { useAuth } from '../../auth/AuthContext'
import { readSessionToken } from '../../auth/sessionStorage'
import { evaluationApi } from '../api/evaluationApi'
import type { EvaluationSchema } from '../api/evaluationApi'
import {
  SCHEMA_NAME_MAX_LENGTH,
  jsonValuesEqual,
  parseAndValidateSchemaFields,
  validateSchemaName,
} from '../utils'
import { ModalCloseButton } from './ModalCloseButton'

export type EvaluationSchemaDialogMode = 'create' | 'edit' | 'new-version'

type EvaluationSchemaDialogProps = {
  projectId: string
  open: boolean
  mode?: EvaluationSchemaDialogMode
  schema?: EvaluationSchema | null
  onClose: () => void
  onSaved: (schema: EvaluationSchema) => void
}

const DEFAULT_SCHEMA_FIELDS = '{}'

export function EvaluationSchemaDialog({
  projectId,
  open,
  mode,
  schema,
  onClose,
  onSaved,
}: EvaluationSchemaDialogProps) {
  const resolvedMode: EvaluationSchemaDialogMode =
    mode ?? (schema ? 'edit' : 'create')
  const isNewVersion = resolvedMode === 'new-version'
  const isEdit = resolvedMode === 'edit'

  const { logout } = useAuth()
  const titleId = useId()
  const nameId = useId()
  const nameHintId = useId()
  const fieldsId = useId()

  const nameRef = useRef<HTMLInputElement>(null)
  const jsonRef = useRef<HTMLTextAreaElement>(null)
  const previousFocusRef = useRef<HTMLElement | null>(null)

  const [name, setName] = useState('')
  const [rawJson, setRawJson] = useState(DEFAULT_SCHEMA_FIELDS)
  const [nameError, setNameError] = useState('')
  const [fieldsError, setFieldsError] = useState('')
  const [submitError, setSubmitError] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)

  useEffect(() => {
    if (!open) return
    previousFocusRef.current = document.activeElement as HTMLElement | null
    setNameError('')
    setFieldsError('')
    setSubmitError('')
    setIsSubmitting(false)

    if (schema) {
      setName(schema.name)
      setRawJson(JSON.stringify(schema.fields, null, 2))
    } else {
      setName('')
      setRawJson(DEFAULT_SCHEMA_FIELDS)
    }

    if (window.matchMedia('(min-width: 768px)').matches) {
      if (resolvedMode === 'new-version') {
        jsonRef.current?.focus()
      } else {
        nameRef.current?.focus()
      }
    }
    return () => {
      previousFocusRef.current?.focus?.()
    }
  }, [open, schema, resolvedMode])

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

  const nextVersionNumber = schema ? schema.latest_version + 1 : 2

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (isSubmitting) return

    setSubmitError('')
    const nextNameError = isNewVersion ? null : validateSchemaName(name)
    setNameError(nextNameError ?? '')

    const parsed = parseAndValidateSchemaFields(rawJson)
    if (parsed.error || !parsed.fields) {
      setFieldsError(parsed.error ?? 'Invalid JSON schema.')
      if (nextNameError) nameRef.current?.focus()
      else jsonRef.current?.focus()
      return
    }

    if (isNewVersion && schema && jsonValuesEqual(parsed.fields, schema.fields)) {
      setFieldsError('Modify the JSON fields to create a new schema version.')
      jsonRef.current?.focus()
      return
    }
    setFieldsError('')

    if (nextNameError) {
      nameRef.current?.focus()
      return
    }

    const token = readSessionToken()
    if (!token) {
      logout()
      return
    }

    setIsSubmitting(true)
    try {
      const trimmedName = name.trim()
      let saved: EvaluationSchema
      if (isNewVersion && schema) {
        saved = await evaluationApi.updateSchema(
          projectId,
          schema.id,
          { fields: parsed.fields },
          token,
        )
      } else if (isEdit && schema) {
        saved = await evaluationApi.updateSchema(
          projectId,
          schema.id,
          {
            name: trimmedName !== schema.name ? trimmedName : undefined,
            fields: parsed.fields,
          },
          token,
        )
      } else {
        saved = await evaluationApi.createSchema(
          projectId,
          {
            name: trimmedName,
            fields: parsed.fields,
          },
          token,
        )
      }
      onClose()
      onSaved(saved)
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        if (err.status === 401) {
          logout()
          return
        }
        if (err.status === 409 && !isNewVersion) {
          setNameError(err.message)
          nameRef.current?.focus()
        } else {
          setSubmitError(err.message)
        }
      } else {
        setSubmitError('Unable to save evaluation schema. Try again.')
      }
    } finally {
      setIsSubmitting(false)
    }
  }

  function handleFormatJson() {
    const parsed = parseAndValidateSchemaFields(rawJson)
    if (parsed.error || !parsed.fields) {
      setFieldsError(parsed.error ?? 'Schema fields must be valid JSON.')
      jsonRef.current?.focus()
      return
    }
    setRawJson(JSON.stringify(parsed.fields, null, 2))
    setFieldsError('')
  }

  const title = isNewVersion
    ? `New schema version (v${nextVersionNumber})`
    : isEdit
      ? 'Edit evaluation schema'
      : 'Create evaluation schema'

  const description = isNewVersion
    ? `Creates immutable version v${nextVersionNumber} for "${schema?.name ?? ''}". Previous versions remain unchanged for historical runs.`
    : isEdit
      ? `Rename the schema or update its fields. Modifying fields creates v${nextVersionNumber}.`
      : 'Define the evaluation schema fields as a JSON object used when recording prompt evaluations.'

  const submitLabel = isSubmitting
    ? isNewVersion
      ? `Creating v${nextVersionNumber}…`
      : isEdit
        ? 'Saving…'
        : 'Creating…'
    : isNewVersion
      ? `Create v${nextVersionNumber}`
      : isEdit
        ? 'Save changes'
        : 'Create evaluation schema'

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
            <h2 id={titleId}>{title}</h2>
            <p>{description}</p>
          </div>
          <ModalCloseButton disabled={isSubmitting} onClick={onClose} />
        </div>

        <form className="modal-dialog__form" onSubmit={handleSubmit} noValidate>
          {submitError && (
            <div className="projects-error-banner" role="alert">
              <span>{submitError}</span>
            </div>
          )}

          {!isNewVersion && (
            <div className="field-group">
              <label htmlFor={nameId}>Schema name</label>
              <input
                id={nameId}
                ref={nameRef}
                name="schemaName"
                type="text"
                autoComplete="off"
                spellCheck={false}
                value={name}
                maxLength={SCHEMA_NAME_MAX_LENGTH}
                disabled={isSubmitting}
                aria-invalid={Boolean(nameError)}
                aria-describedby={nameHintId}
                placeholder="quality-review…"
                onChange={(event) => {
                  setName(event.target.value)
                  if (nameError) setNameError('')
                }}
              />
              {nameError ? (
                <p className="field-error" role="alert">
                  {nameError}
                </p>
              ) : (
                <p id={nameHintId} className="field-hint">
                  Unique name within this project (up to {SCHEMA_NAME_MAX_LENGTH} characters).
                </p>
              )}
            </div>
          )}

          <div className="field-group">
            <div className="evals-json-header">
              <label htmlFor={fieldsId}>Fields (JSON)</label>
              <button
                type="button"
                className="secondary-button evals-compact-btn"
                disabled={isSubmitting}
                onClick={handleFormatJson}
              >
                Format JSON
              </button>
            </div>
            <JsonEditor
              id={fieldsId}
              name="schemaFields"
              ariaLabel="Evaluation schema fields JSON"
              value={rawJson}
              onChange={(val) => {
                setRawJson(val)
                if (fieldsError) setFieldsError('')
              }}
              disabled={isSubmitting}
              invalid={Boolean(fieldsError)}
              rows={10}
              textareaRef={jsonRef}
            />
            {fieldsError ? (
              <p className="field-error" role="alert">
                {fieldsError}
              </p>
            ) : (
              <p className="field-hint">
                Must be a valid JSON object (up to 64 KiB).
              </p>
            )}
          </div>

          <div className="modal-dialog__actions">
            <button
              type="button"
              className="secondary-button"
              disabled={isSubmitting}
              onClick={onClose}
            >
              Cancel
            </button>
            <button type="submit" className="primary-button" disabled={isSubmitting}>
              {submitLabel}
            </button>
          </div>
        </form>
      </section>
    </div>
  )
}
