import { useEffect, useId, useRef, useState } from 'react'
import type { FormEvent, MouseEvent as ReactMouseEvent } from 'react'
import { ApiError } from '../../../lib/api/client'
import { useAuth } from '../../auth/AuthContext'
import { readSessionToken } from '../../auth/sessionStorage'
import { useProjectsActions } from '../ProjectsContext'
import { projectApi } from '../api/projectApi'
import type { Project } from '../api/projectApi'
import { RoleBadge } from './RoleBadge'
import {
  PROJECT_DESCRIPTION_MAX_LENGTH,
  PROJECT_NAME_MAX_LENGTH,
  formatDateTime,
  navigate,
  projectPath,
  validateProjectDescription,
  validateProjectName,
} from '../utils'

function handleLinkClick(event: ReactMouseEvent<HTMLAnchorElement>, href: string) {
  if (
    event.defaultPrevented ||
    event.button !== 0 ||
    event.metaKey ||
    event.ctrlKey ||
    event.shiftKey ||
    event.altKey
  ) {
    return
  }
  event.preventDefault()
  navigate(href)
}

export function ProjectSettingsPage({
  projectId,
  fallbackProject,
}: {
  projectId: string
  fallbackProject: Project | null
}) {
  const { logout } = useAuth()
  const { updateProject, deleteProject } = useProjectsActions()

  const nameId = useId()
  const descId = useId()
  const deleteDialogTitleId = useId()
  const nameRef = useRef<HTMLInputElement>(null)
  const descRef = useRef<HTMLTextAreaElement>(null)

  const [project, setProject] = useState<Project | null>(
    fallbackProject?.id === projectId ? fallbackProject : null,
  )
  const [isLoading, setIsLoading] = useState(true)
  const [loadError, setLoadError] = useState<{ status: number; message: string } | null>(null)

  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [fieldErrors, setFieldErrors] = useState<{ name?: string; description?: string }>({})
  const [saveError, setSaveError] = useState('')
  const [saveSuccess, setSaveSuccess] = useState('')
  const [isSaving, setIsSaving] = useState(false)

  const [deleteDialogOpen, setDeleteDialogOpen] = useState(false)
  const [deleteError, setDeleteError] = useState('')
  const [isDeleting, setIsDeleting] = useState(false)

  useEffect(() => {
    const initial = fallbackProject?.id === projectId ? fallbackProject : null
    setProject(initial)
    setName(initial?.name ?? '')
    setDescription(initial?.description ?? '')
    setFieldErrors({})
    setSaveError('')
    setSaveSuccess('')
    setLoadError(null)
    setDeleteDialogOpen(false)
    setDeleteError('')

    const token = readSessionToken()
    if (!token) {
      setIsLoading(false)
      return
    }

    const controller = new AbortController()
    setIsLoading(true)

    projectApi.get(projectId, token, controller.signal).then(
      (nextProject) => {
        setProject(nextProject)
        setName(nextProject.name)
        setDescription(nextProject.description ?? '')
        setIsLoading(false)
      },
      (err: unknown) => {
        if (err instanceof DOMException && err.name === 'AbortError') return
        if (err instanceof ApiError) {
          if (err.status === 401) {
            logout()
            return
          }
          setLoadError({ status: err.status, message: err.message })
        } else {
          setLoadError({ status: 0, message: 'Could not load project settings.' })
        }
        setIsLoading(false)
      },
    )

    return () => controller.abort()
  }, [projectId, logout])

  useEffect(() => {
    if (!deleteDialogOpen) return
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !isDeleting) {
        setDeleteDialogOpen(false)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [deleteDialogOpen, isDeleting])

  const isOwner = project?.role === 'owner'
  const normalizedDesc = description.trim() ? description.trim() : null
  const isDirty = Boolean(
    project &&
      isOwner &&
      (name.trim() !== project.name || normalizedDesc !== (project.description ?? null)),
  )

  useEffect(() => {
    if (!isDirty) return
    const onBeforeUnload = (event: BeforeUnloadEvent) => {
      event.preventDefault()
    }
    window.addEventListener('beforeunload', onBeforeUnload)
    return () => window.removeEventListener('beforeunload', onBeforeUnload)
  }, [isDirty])

  if (loadError) {
    return (
      <div className="shell-page">
        <div className="shell-empty-state shell-empty-state--page" role="alert">
          <h1>{loadError.status === 403 ? 'Access denied' : loadError.status === 404 ? 'Project not found' : 'Unable to load settings'}</h1>
          <p>{loadError.message}</p>
          <a
            href="/projects"
            className="secondary-button empty-state-action"
            onClick={(event) => handleLinkClick(event, '/projects')}
          >
            Back to projects
          </a>
        </div>
      </div>
    )
  }

  if (!project && isLoading) {
    return (
      <div className="shell-page" aria-busy="true" aria-label="Loading project settings">
        <div className="projects-skeleton">
          <div className="projects-skeleton__row" />
          <div className="projects-skeleton__row" />
        </div>
      </div>
    )
  }

  if (!project) return null

  function validate(): { name?: string; description?: string } {
    const errors: { name?: string; description?: string } = {}
    const nameError = validateProjectName(name)
    if (nameError) errors.name = nameError
    const descError = validateProjectDescription(description)
    if (descError) errors.description = descError
    setFieldErrors(errors)
    return errors
  }

  async function handleSave(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!isOwner || isSaving || !project) return

    setSaveError('')
    setSaveSuccess('')
    if (!isDirty) {
      setSaveSuccess('No changes to save.')
      return
    }
    const errors = validate()
    if (Object.keys(errors).length > 0) {
      if (errors.name) nameRef.current?.focus()
      else descRef.current?.focus()
      return
    }

    setIsSaving(true)
    try {
      const updated = await updateProject(project.id, {
        name: name.trim(),
        description: normalizedDesc,
      })
      setProject(updated)
      setName(updated.name)
      setDescription(updated.description ?? '')
      setSaveSuccess('Project details updated.')
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setSaveError(err.message)
      } else {
        setSaveError('Could not save changes. Check your connection and try again.')
      }
    } finally {
      setIsSaving(false)
    }
  }

  async function handleDeleteConfirm() {
    if (!isOwner || isDeleting || !project) return
    setDeleteError('')
    setIsDeleting(true)
    try {
      await deleteProject(project.id)
      setDeleteDialogOpen(false)
      navigate('/projects', true)
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setDeleteError(err.message)
      } else {
        setDeleteError('Could not delete project. Check your connection and try again.')
      }
    } finally {
      setIsDeleting(false)
    }
  }

  return (
    <div className="shell-page">
      <div className="shell-page__heading">
        <div>
          <p className="shell-breadcrumb">
            <a href="/projects" onClick={(event) => handleLinkClick(event, '/projects')}>
              Projects
            </a>
            <span>/</span>
            <a
              href={projectPath(project.id, 'overview')}
              onClick={(event) => handleLinkClick(event, projectPath(project.id, 'overview'))}
            >
              {project.name}
            </a>
            <span>/</span>
            Project settings
          </p>
          <div className="overview-title-row">
            <h1>Project settings</h1>
            <RoleBadge role={project.role} />
          </div>
          <p className="shell-page__description">
            Review project details, metadata, and ownership permissions.
          </p>
        </div>
      </div>

      <div className="settings-stack">
        {!isOwner && (
          <div className="settings-notice" role="status">
            Only project owners can update project details or delete this project. Your current role is{' '}
            <strong>Collaborator</strong>.
          </div>
        )}

        <section className="settings-card" aria-labelledby="general-settings-heading">
          <div className="settings-card__header">
            <h2 id="general-settings-heading">General</h2>
            <p>Project name and summary visible to all project members.</p>
          </div>

          <form className="settings-form" onSubmit={handleSave} noValidate>
            {saveError && (
              <p className="form-error" role="alert">
                {saveError}
              </p>
            )}
            {saveSuccess && (
              <p className="settings-success" role="status" aria-live="polite">
                {saveSuccess}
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
                  setSaveSuccess('')
                  if (fieldErrors.name) setFieldErrors((prev) => ({ ...prev, name: undefined }))
                }}
                aria-invalid={Boolean(fieldErrors.name)}
                aria-describedby={fieldErrors.name ? `${nameId}-error` : undefined}
                disabled={!isOwner || isLoading || isSaving}
              />
              {fieldErrors.name && (
                <p id={`${nameId}-error`} className="field-error" role="alert">
                  {fieldErrors.name}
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
                  setSaveSuccess('')
                  if (fieldErrors.description) {
                    setFieldErrors((prev) => ({ ...prev, description: undefined }))
                  }
                }}
                placeholder={isOwner ? 'Summarize what this project evaluates or ships…' : 'No description provided.'}
                aria-invalid={Boolean(fieldErrors.description)}
                aria-describedby={fieldErrors.description ? `${descId}-error` : `${descId}-hint`}
                disabled={!isOwner || isLoading || isSaving}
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

            <div className="settings-meta-row">
              <div>
                <span className="settings-meta-row__label">Created</span>
                <span className="tabular-nums">{formatDateTime(project.created_at)}</span>
              </div>
              <div>
                <span className="settings-meta-row__label">Last updated</span>
                <span className="tabular-nums">{formatDateTime(project.updated_at)}</span>
              </div>
            </div>

            {isOwner && (
              <div className="settings-card__footer">
                <button
                  type="submit"
                  className="primary-button"
                  disabled={isSaving}
                >
                  {isSaving ? 'Saving…' : 'Save changes'}
                </button>
              </div>
            )}
          </form>
        </section>

        {isOwner && (
          <section className="settings-card settings-card--danger" aria-labelledby="danger-zone-heading">
            <div className="settings-card__header">
              <h2 id="danger-zone-heading">Delete project</h2>
              <p>
                Permanently delete this project and all associated prompts, versions, experiments, and
                runs. This action cannot be undone.
              </p>
            </div>
            <div className="settings-card__footer">
              <button
                type="button"
                className="danger-button"
                onClick={() => {
                  setDeleteError('')
                  setDeleteDialogOpen(true)
                }}
              >
                Delete project
              </button>
            </div>
          </section>
        )}
      </div>

      {deleteDialogOpen && (
        <div
          className="modal-backdrop"
          role="presentation"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget && !isDeleting) {
              setDeleteDialogOpen(false)
            }
          }}
        >
          <section
            className="modal-dialog modal-dialog--compact"
            role="dialog"
            aria-modal="true"
            aria-labelledby={deleteDialogTitleId}
          >
            <div className="modal-dialog__header">
              <div>
                <h2 id={deleteDialogTitleId}>Delete {project.name}?</h2>
                <p>
                  This permanently deletes the project and all associated data. This action cannot be
                  undone.
                </p>
              </div>
            </div>

            {deleteError && (
              <p className="form-error" role="alert">
                {deleteError}
              </p>
            )}

            <div className="modal-dialog__footer">
              <button
                type="button"
                className="secondary-button"
                onClick={() => setDeleteDialogOpen(false)}
                disabled={isDeleting}
              >
                Cancel
              </button>
              <button
                type="button"
                className="danger-button"
                onClick={() => void handleDeleteConfirm()}
                disabled={isDeleting}
              >
                {isDeleting ? 'Deleting…' : 'Delete project'}
              </button>
            </div>
          </section>
        </div>
      )}
    </div>
  )
}
