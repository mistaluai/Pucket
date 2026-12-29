import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { ApiError } from '../../../lib/api/client'
import { useAuth } from '../../auth/AuthContext'
import { readSessionToken } from '../../auth/sessionStorage'
import type { Project } from '../../projects/api/projectApi'
import { formatFullDateTime, projectPath } from '../../projects/utils'
import { evaluationApi } from '../api/evaluationApi'
import type { EvaluationSchema } from '../api/evaluationApi'
import {
  evaluationsPath,
  extractStructuredFields,
  handleClientNavigation,
} from '../utils'
import { ArchiveEvaluationDialog } from './ArchiveEvaluationDialog'
import { EvaluationSchemaDialog } from './EvaluationSchemaDialog'
import type { EvaluationSchemaDialogMode } from './EvaluationSchemaDialog'

export function EvaluationDetailPage({
  projectId,
  schemaId,
  project,
}: {
  projectId: string
  schemaId: string
  project: Project | null
}) {
  const { logout } = useAuth()

  const [schema, setSchema] = useState<EvaluationSchema | null>(null)
  const [schemaLoading, setSchemaLoading] = useState(true)
  const [schemaError, setSchemaError] = useState('')
  const [schemaNotFound, setSchemaNotFound] = useState(false)

  const [showRawJson, setShowRawJson] = useState(false)
  const [copiedJson, setCopiedJson] = useState(false)
  const [copiedSchemaId, setCopiedSchemaId] = useState(false)
  const [actionMessage, setActionMessage] = useState('')
  const [dialogMode, setDialogMode] = useState<EvaluationSchemaDialogMode | null>(null)
  const [archiveOpen, setArchiveOpen] = useState(false)
  const [isRestoring, setIsRestoring] = useState(false)

  const schemaAbortRef = useRef<AbortController | null>(null)
  const copyJsonTimerRef = useRef<number | null>(null)
  const copyIdTimerRef = useRef<number | null>(null)

  useEffect(() => {
    return () => {
      if (copyJsonTimerRef.current !== null) window.clearTimeout(copyJsonTimerRef.current)
      if (copyIdTimerRef.current !== null) window.clearTimeout(copyIdTimerRef.current)
    }
  }, [])

  const loadSchema = useCallback(async () => {
    schemaAbortRef.current?.abort()
    const controller = new AbortController()
    schemaAbortRef.current = controller

    const token = readSessionToken()
    if (!token) {
      logout()
      return
    }

    setSchemaLoading(true)
    setSchemaError('')
    setSchemaNotFound(false)
    try {
      const data = await evaluationApi.getSchema(
        projectId,
        schemaId,
        token,
        controller.signal,
      )
      setSchema(data)
    } catch (err: unknown) {
      if (err instanceof DOMException && err.name === 'AbortError') return
      if (err instanceof ApiError) {
        if (err.status === 401) {
          logout()
          return
        }
        if (err.status === 404) {
          setSchemaNotFound(true)
          return
        }
        setSchemaError(err.message)
      } else {
        setSchemaError('Unable to load evaluation schema.')
      }
    } finally {
      setSchemaLoading(false)
    }
  }, [projectId, schemaId, logout])

  useEffect(() => {
    setSchema(null)
    setActionMessage('')
    void loadSchema()
    return () => {
      schemaAbortRef.current?.abort()
    }
  }, [loadSchema])

  const structuredFields = useMemo(
    () => (schema ? extractStructuredFields(schema.fields) : null),
    [schema],
  )

  async function handleRestore() {
    if (!schema || isRestoring) return
    const token = readSessionToken()
    if (!token) {
      logout()
      return
    }
    setIsRestoring(true)
    setSchemaError('')
    try {
      const restored = await evaluationApi.restoreSchema(projectId, schema.id, token)
      setSchema(restored)
      setActionMessage(`Restored "${restored.name}".`)
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        if (err.status === 401) {
          logout()
          return
        }
        setSchemaError(err.message)
      } else {
        setSchemaError('Unable to restore evaluation schema.')
      }
    } finally {
      setIsRestoring(false)
    }
  }

  async function handleCopySchemaJson() {
    if (!schema) return
    try {
      await navigator.clipboard.writeText(JSON.stringify(schema.fields, null, 2))
      setCopiedJson(true)
      if (copyJsonTimerRef.current !== null) window.clearTimeout(copyJsonTimerRef.current)
      copyJsonTimerRef.current = window.setTimeout(() => setCopiedJson(false), 1500)
    } catch {
      // Clipboard API may be unavailable.
    }
  }

  async function handleCopySchemaId() {
    if (!schema) return
    try {
      await navigator.clipboard.writeText(schema.id)
      setCopiedSchemaId(true)
      if (copyIdTimerRef.current !== null) window.clearTimeout(copyIdTimerRef.current)
      copyIdTimerRef.current = window.setTimeout(() => setCopiedSchemaId(false), 1500)
    } catch {
      // Clipboard API may be unavailable.
    }
  }

  if (schemaLoading) {
    return (
      <div className="shell-page">
        <div className="projects-skeleton" aria-busy="true" aria-label="Loading evaluation">
          <div className="projects-skeleton__row" />
          <div className="projects-skeleton__row" />
        </div>
      </div>
    )
  }

  if (schemaNotFound || !schema) {
    return (
      <div className="shell-page">
        <div className="shell-empty-state shell-empty-state--page">
          <h1>Evaluation schema not found</h1>
          <p>
            {schemaError ||
              'This evaluation schema does not exist in the selected project or you do not have access.'}
          </p>
          <a
            href={evaluationsPath(projectId)}
            className="secondary-button empty-state-action"
            onClick={(event) => handleClientNavigation(event, evaluationsPath(projectId))}
          >
            Back to evaluations
          </a>
        </div>
      </div>
    )
  }

  return (
    <div className="shell-page">
      <div className="shell-page__heading">
        <div>
          <p className="shell-breadcrumb">
            <a href="/projects" onClick={(event) => handleClientNavigation(event, '/projects')}>
              Projects
            </a>
            <span>/</span>
            <a
              href={projectPath(projectId, 'overview')}
              onClick={(event) => handleClientNavigation(event, projectPath(projectId, 'overview'))}
            >
              {project?.name ?? 'Project'}
            </a>
            <span>/</span>
            <a
              href={evaluationsPath(projectId)}
              onClick={(event) => handleClientNavigation(event, evaluationsPath(projectId))}
            >
              Evaluations
            </a>
            <span>/</span>
            {schema.name}
          </p>
          <div className="evals-detail-title">
            <h1 className="font-mono">{schema.name}</h1>
            <span
              className={`evals-status-badge ${schema.archived_at ? 'evals-status-badge--archived' : 'evals-status-badge--active'}`}
            >
              {schema.archived_at ? 'Archived' : 'Active'}
            </span>
            <span className="evals-version-tag font-mono">v{schema.latest_version}</span>
          </div>
          <p className="shell-page__description">
            Evaluation schema definition and rubric fields.
          </p>
        </div>

        <div className="evals-header-actions">
          {!schema.archived_at ? (
            <>
              <button
                type="button"
                className="primary-button"
                onClick={() => setDialogMode('new-version')}
              >
                New version
              </button>
              <button
                type="button"
                className="secondary-button"
                onClick={() => setDialogMode('edit')}
              >
                Edit schema
              </button>
              <button
                type="button"
                className="danger-outline-button"
                onClick={() => setArchiveOpen(true)}
              >
                Archive schema
              </button>
            </>
          ) : (
            <button
              type="button"
              className="primary-button"
              disabled={isRestoring}
              onClick={() => void handleRestore()}
            >
              {isRestoring ? 'Restoring…' : 'Restore schema'}
            </button>
          )}
        </div>
      </div>

      {actionMessage && (
        <div className="evals-success-banner" role="status">
          <span>{actionMessage}</span>
          <button
            type="button"
            className="secondary-button"
            onClick={() => setActionMessage('')}
          >
            Dismiss
          </button>
        </div>
      )}

      {schemaError && (
        <div className="projects-error-banner" role="alert">
          <span>{schemaError}</span>
        </div>
      )}

      <section className="evals-panel" aria-label="Schema configuration">
        <div className="evals-panel__header">
          <div>
            <h2>Schema configuration</h2>
            <p className="evals-panel__meta">
              Created {formatFullDateTime(schema.created_at)} · Updated{' '}
              {formatFullDateTime(schema.updated_at)}
              {schema.archived_at
                ? ` · Archived ${formatFullDateTime(schema.archived_at)}`
                : ''}
            </p>
          </div>
          <div className="evals-panel__actions evals-header-actions">
            <button
              type="button"
              className="secondary-button evals-compact-btn"
              onClick={() => void handleCopySchemaId()}
            >
              {copiedSchemaId ? 'Copied ID' : 'Copy schema ID'}
            </button>
            <button
              type="button"
              className="secondary-button evals-compact-btn"
              onClick={() => setShowRawJson((prev) => !prev)}
            >
              {showRawJson ? 'Hide raw JSON' : 'Show raw JSON'}
            </button>
          </div>
        </div>

        {structuredFields !== null && structuredFields.length > 0 ? (
          <div className="projects-table-wrap">
            <table className="projects-table">
              <thead>
                <tr>
                  <th>Score field</th>
                  <th>Type</th>
                  <th>Constraints</th>
                  <th>Description</th>
                </tr>
              </thead>
              <tbody>
                {structuredFields.map((field) => {
                  const bounds: string[] = []
                  if (field.minimum !== undefined) bounds.push(`min: ${field.minimum}`)
                  if (field.maximum !== undefined) bounds.push(`max: ${field.maximum}`)
                  return (
                    <tr key={field.id}>
                      <td className="font-mono">{field.name}</td>
                      <td className="font-mono">{field.type}</td>
                      <td className="font-mono">
                        {bounds.length > 0 ? bounds.join(', ') : '—'}
                      </td>
                      <td>{field.description || '—'}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <pre className="evals-code-block">{JSON.stringify(schema.fields, null, 2)}</pre>
        )}

        {showRawJson && structuredFields !== null && structuredFields.length > 0 && (
          <div className="evals-raw-json-wrap">
            <div className="evals-payload-block__head">
              <span>Raw JSON schema</span>
              <button
                type="button"
                className="secondary-button evals-compact-btn"
                onClick={() => void handleCopySchemaJson()}
              >
                {copiedJson ? 'Copied' : 'Copy JSON'}
              </button>
            </div>
            <pre className="evals-code-block">{JSON.stringify(schema.fields, null, 2)}</pre>
          </div>
        )}
      </section>

      <EvaluationSchemaDialog
        projectId={projectId}
        open={Boolean(dialogMode)}
        mode={dialogMode ?? 'edit'}
        schema={schema}
        onClose={() => setDialogMode(null)}
        onSaved={(updated) => {
          setSchema(updated)
          setActionMessage(
            dialogMode === 'new-version'
              ? `Created v${updated.latest_version} for "${updated.name}".`
              : `Updated "${updated.name}" (v${updated.latest_version}).`,
          )
        }}
      />

      <ArchiveEvaluationDialog
        projectId={projectId}
        schema={archiveOpen ? schema : null}
        onClose={() => setArchiveOpen(false)}
        onArchived={(_id, archivedAt) => {
          setSchema((prev) => (prev ? { ...prev, archived_at: archivedAt } : prev))
          setActionMessage('Archived evaluation schema.')
        }}
      />
    </div>
  )
}
