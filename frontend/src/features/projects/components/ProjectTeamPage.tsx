import { useEffect, useId, useRef, useState } from 'react'
import type { FormEvent, MouseEvent as ReactMouseEvent } from 'react'
import { ApiError } from '../../../lib/api/client'
import { useAuth } from '../../auth/AuthContext'
import { readSessionToken } from '../../auth/sessionStorage'
import { projectApi } from '../api/projectApi'
import type { Project, ProjectMember } from '../api/projectApi'
import { RoleBadge } from './RoleBadge'
import { formatDate, navigate, projectPath } from '../utils'

const emailPattern = /^[^@\s]+@[^@\s]+\.[^@\s]+$/

function useIsMobile(): boolean {
  const [isMobile, setIsMobile] = useState(
    () => window.matchMedia('(max-width: 767px)').matches,
  )

  useEffect(() => {
    const media = window.matchMedia('(max-width: 767px)')
    const onChange = (event: MediaQueryListEvent) => setIsMobile(event.matches)
    setIsMobile(media.matches)
    media.addEventListener('change', onChange)
    return () => media.removeEventListener('change', onChange)
  }, [])

  return isMobile
}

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

export function ProjectTeamPage({
  projectId,
  fallbackProject,
}: {
  projectId: string
  fallbackProject: Project | null
}) {
  const { user, logout } = useAuth()
  const isMobile = useIsMobile()
  const emailId = useId()
  const removeDialogTitleId = useId()
  const emailRef = useRef<HTMLInputElement>(null)

  const [project, setProject] = useState<Project | null>(
    fallbackProject?.id === projectId ? fallbackProject : null,
  )
  const [members, setMembers] = useState<ProjectMember[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [loadError, setLoadError] = useState<{ status: number; message: string } | null>(null)

  const [email, setEmail] = useState('')
  const [emailError, setEmailError] = useState('')
  const [addError, setAddError] = useState('')
  const [addSuccess, setAddSuccess] = useState('')
  const [isAdding, setIsAdding] = useState(false)

  const [memberToRemove, setMemberToRemove] = useState<ProjectMember | null>(null)
  const [removeError, setRemoveError] = useState('')
  const [isRemoving, setIsRemoving] = useState(false)

  useEffect(() => {
    setProject(fallbackProject?.id === projectId ? fallbackProject : null)
    setMembers([])
    setLoadError(null)
    setEmail('')
    setEmailError('')
    setAddError('')
    setAddSuccess('')
    setMemberToRemove(null)
    setRemoveError('')

    const token = readSessionToken()
    if (!token) {
      setIsLoading(false)
      return
    }

    const controller = new AbortController()
    setIsLoading(true)

    Promise.all([
      projectApi.get(projectId, token, controller.signal),
      projectApi.listMembers(projectId, token, controller.signal),
    ]).then(
      ([nextProject, membersResponse]) => {
        setProject(nextProject)
        setMembers(membersResponse.items)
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
          setLoadError({ status: 0, message: 'Could not load project team.' })
        }
        setIsLoading(false)
      },
    )

    return () => controller.abort()
  }, [projectId, logout])

  useEffect(() => {
    if (!memberToRemove) return
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !isRemoving) {
        setMemberToRemove(null)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [memberToRemove, isRemoving])

  if (loadError) {
    return (
      <div className="shell-page">
        <div className="shell-empty-state shell-empty-state--page" role="alert">
          <h1>
            {loadError.status === 403
              ? 'Access denied'
              : loadError.status === 404
                ? 'Project not found'
                : 'Unable to load team'}
          </h1>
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
      <div className="shell-page" aria-busy="true" aria-label="Loading project team">
        <div className="projects-skeleton">
          <div className="projects-skeleton__row" />
          <div className="projects-skeleton__row" />
        </div>
      </div>
    )
  }

  if (!project) return null

  const isOwner = project.role === 'owner'

  async function handleAddMember(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!isOwner || isAdding || !project) return

    setAddError('')
    setAddSuccess('')
    const trimmed = email.trim()
    if (!trimmed) {
      setEmailError('Enter a collaborator email address.')
      emailRef.current?.focus()
      return
    }
    if (!emailPattern.test(trimmed)) {
      setEmailError('Enter a valid email address.')
      emailRef.current?.focus()
      return
    }

    const token = readSessionToken()
    if (!token) {
      logout()
      return
    }

    setIsAdding(true)
    try {
      const added = await projectApi.addMember(project.id, { email: trimmed }, token)
      setMembers((prev) => [...prev, added])
      setEmail('')
      setEmailError('')
      setAddSuccess(`Added ${added.full_name || added.email} as a collaborator.`)
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        if (err.status === 401) {
          logout()
          return
        }
        setAddError(err.message)
      } else {
        setAddError('Could not add collaborator. Check your connection and try again.')
      }
    } finally {
      setIsAdding(false)
    }
  }

  async function handleRemoveConfirm() {
    if (!isOwner || isRemoving || !project || !memberToRemove) return

    const token = readSessionToken()
    if (!token) {
      logout()
      return
    }

    setRemoveError('')
    setIsRemoving(true)
    try {
      await projectApi.removeMember(project.id, memberToRemove.user_id, token)
      setMembers((prev) => prev.filter((item) => item.user_id !== memberToRemove.user_id))
      setMemberToRemove(null)
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        if (err.status === 401) {
          logout()
          return
        }
        setRemoveError(err.message)
      } else {
        setRemoveError('Could not remove collaborator. Check your connection and try again.')
      }
    } finally {
      setIsRemoving(false)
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
            Team
          </p>
          <div className="overview-title-row">
            <h1>Team</h1>
            <RoleBadge role={project.role} />
          </div>
          <p className="shell-page__description">
            View project members and manage collaborator access.
          </p>
        </div>
      </div>

      <div className="team-stack">
        {!isOwner ? (
          <div className="settings-notice" role="status">
            Only project owners can add or remove collaborators. Your current role is{' '}
            <strong>Collaborator</strong>.
          </div>
        ) : (
          <section className="settings-card" aria-labelledby="add-collaborator-heading">
            <div className="settings-card__header">
              <h2 id="add-collaborator-heading">Add collaborator</h2>
              <p>Invite an existing Pucket user by email address to collaborate on this project.</p>
            </div>

            <form className="team-add-form" onSubmit={handleAddMember} noValidate>
              {addError && (
                <p className="form-error" role="alert">
                  {addError}
                </p>
              )}
              {addSuccess && (
                <p className="settings-success" role="status" aria-live="polite">
                  {addSuccess}
                </p>
              )}

              <div className="team-add-form__row">
                <div className="field-group team-add-form__field">
                  <label htmlFor={emailId}>Collaborator email</label>
                  <input
                    id={emailId}
                    ref={emailRef}
                    name="collaborator-email"
                    type="email"
                    autoComplete="off"
                    spellCheck={false}
                    value={email}
                    onChange={(event) => {
                      setEmail(event.target.value)
                      setAddError('')
                      setAddSuccess('')
                      if (emailError) setEmailError('')
                    }}
                    placeholder="colleague@company.com…"
                    aria-invalid={Boolean(emailError)}
                    aria-describedby={emailError ? `${emailId}-error` : undefined}
                    disabled={isAdding}
                  />
                  {emailError && (
                    <p id={`${emailId}-error`} className="field-error" role="alert">
                      {emailError}
                    </p>
                  )}
                </div>

                <button type="submit" className="primary-button team-add-form__submit" disabled={isAdding}>
                  {isAdding ? 'Adding…' : 'Add collaborator'}
                </button>
              </div>
            </form>
          </section>
        )}

        <section aria-labelledby="members-heading">
          <div className="team-members-header">
            <h2 id="members-heading" className="section-heading">
              Members
            </h2>
            <span className="team-members-count tabular-nums">{members.length}</span>
          </div>

          {isLoading ? (
            <div className="projects-skeleton" aria-busy="true" aria-label="Loading members">
              <div className="projects-skeleton__row" />
              <div className="projects-skeleton__row" />
            </div>
          ) : isMobile ? (
            <div className="projects-mobile-list" aria-label="Project members">
              {members.map((member) => {
                const canRemove = isOwner && member.user_id !== project.owner_id
                const isSelf = member.user_id === user?.id
                return (
                  <article key={member.user_id} className="project-mobile-card">
                    <div className="project-mobile-card__top">
                      <div className="team-member-cell">
                        <strong className="team-member-cell__name">
                          {member.full_name || member.email}
                          {isSelf && <span className="team-you-tag">You</span>}
                        </strong>
                        {member.full_name && (
                          <span className="team-member-cell__email">{member.email}</span>
                        )}
                      </div>
                      <RoleBadge role={member.role} />
                    </div>
                    <div className="project-mobile-card__meta">
                      <span className="tabular-nums">Joined {formatDate(member.joined_at)}</span>
                      {canRemove && (
                        <button
                          type="button"
                          className="secondary-button team-remove-btn"
                          onClick={() => {
                            setRemoveError('')
                            setMemberToRemove(member)
                          }}
                        >
                          Remove
                        </button>
                      )}
                    </div>
                  </article>
                )
              })}
            </div>
          ) : (
            <div className="projects-table-wrap">
              <table className="projects-table">
                <thead>
                  <tr>
                    <th scope="col">Member</th>
                    <th scope="col">Role</th>
                    <th scope="col">Joined</th>
                    {isOwner && (
                      <th scope="col" className="projects-table__actions-col">
                        <span className="sr-only">Actions</span>
                      </th>
                    )}
                  </tr>
                </thead>
                <tbody>
                  {members.map((member) => {
                    const canRemove = isOwner && member.user_id !== project.owner_id
                    const isSelf = member.user_id === user?.id
                    return (
                      <tr key={member.user_id}>
                        <td>
                          <div className="team-member-cell">
                            <strong className="team-member-cell__name">
                              {member.full_name || member.email}
                              {isSelf && <span className="team-you-tag">You</span>}
                            </strong>
                            {member.full_name && (
                              <span className="team-member-cell__email">{member.email}</span>
                            )}
                          </div>
                        </td>
                        <td>
                          <RoleBadge role={member.role} />
                        </td>
                        <td className="tabular-nums projects-table__date">
                          {formatDate(member.joined_at)}
                        </td>
                        {isOwner && (
                          <td className="projects-table__actions-col">
                            {canRemove && (
                              <button
                                type="button"
                                className="secondary-button team-remove-btn"
                                onClick={() => {
                                  setRemoveError('')
                                  setMemberToRemove(member)
                                }}
                              >
                                Remove
                              </button>
                            )}
                          </td>
                        )}
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>

      {memberToRemove && (
        <div
          className="modal-backdrop"
          role="presentation"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget && !isRemoving) {
              setMemberToRemove(null)
            }
          }}
        >
          <section
            className="modal-dialog modal-dialog--compact"
            role="dialog"
            aria-modal="true"
            aria-labelledby={removeDialogTitleId}
          >
            <div className="modal-dialog__header">
              <div>
                <h2 id={removeDialogTitleId}>
                  Remove {memberToRemove.full_name || memberToRemove.email}?
                </h2>
                <p>
                  Removing this collaborator revokes their access to {project.name}. You can
                  re-invite them later by email.
                </p>
              </div>
            </div>

            {removeError && (
              <p className="form-error" role="alert">
                {removeError}
              </p>
            )}

            <div className="modal-dialog__footer">
              <button
                type="button"
                className="secondary-button"
                onClick={() => setMemberToRemove(null)}
                disabled={isRemoving}
              >
                Cancel
              </button>
              <button
                type="button"
                className="danger-button"
                onClick={() => void handleRemoveConfirm()}
                disabled={isRemoving}
              >
                {isRemoving ? 'Removing…' : 'Remove collaborator'}
              </button>
            </div>
          </section>
        </div>
      )}
    </div>
  )
}
