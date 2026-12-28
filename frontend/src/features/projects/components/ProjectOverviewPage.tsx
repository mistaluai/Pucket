import { useEffect, useMemo, useState } from 'react'
import type { MouseEvent as ReactMouseEvent } from 'react'
import { ApiError } from '../../../lib/api/client'
import { useAuth } from '../../auth/AuthContext'
import { readSessionToken } from '../../auth/sessionStorage'
import { projectApi } from '../api/projectApi'
import type { Project, ProjectMember } from '../api/projectApi'
import { RoleBadge } from './RoleBadge'
import { formatDate, formatDateTime, navigate, projectPath } from '../utils'

type WorkspaceSection = {
  segment: string
  title: string
  description: string
}

const workspaceSections: WorkspaceSection[] = [
  {
    segment: 'prompts',
    title: 'Prompts',
    description: 'Create, version, compare, and promote prompt templates.',
  },
  {
    segment: 'experiments',
    title: 'Experiments',
    description: 'Compare prompt variants and track evaluation outcomes.',
  },
  {
    segment: 'runs',
    title: 'Runs',
    description: 'Inspect execution logs, latency, and model payloads.',
  },
  {
    segment: 'evaluations',
    title: 'Evaluations',
    description: 'Define scoring rubrics and review run quality.',
  },
  {
    segment: 'team',
    title: 'Team',
    description: 'View project collaborators and access roles.',
  },
  {
    segment: 'settings',
    title: 'Project settings',
    description: 'Update project details and manage project lifecycle.',
  },
]

const chevronRightIcon = (
  <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="m9 18 6-6-6-6" />
  </svg>
)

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

export function ProjectOverviewPage({
  projectId,
  fallbackProject,
}: {
  projectId: string
  fallbackProject: Project | null
}) {
  const { logout } = useAuth()
  const [project, setProject] = useState<Project | null>(
    fallbackProject?.id === projectId ? fallbackProject : null,
  )
  const [members, setMembers] = useState<ProjectMember[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<{ status: number; message: string } | null>(null)

  useEffect(() => {
    setProject(fallbackProject?.id === projectId ? fallbackProject : null)
    setMembers([])
    setError(null)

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
          setError({ status: err.status, message: err.message })
        } else {
          setError({ status: 0, message: 'Could not load project details.' })
        }
        setIsLoading(false)
      },
    )

    return () => controller.abort()
  }, [projectId, logout])

  const ownerLabel = useMemo(() => {
    if (!project) return '—'
    const owner = members.find((member) => member.user_id === project.owner_id)
    if (!owner) return isLoading ? 'Loading…' : '—'
    return owner.full_name || owner.email
  }, [project, members, isLoading])

  if (error) {
    const isAccessOrMissing = error.status === 403 || error.status === 404
    return (
      <div className="shell-page">
        <div className="shell-empty-state shell-empty-state--page" role="alert">
          <h1>{error.status === 403 ? 'Access denied' : error.status === 404 ? 'Project not found' : 'Unable to load project'}</h1>
          <p>{error.message}</p>
          <a
            href="/projects"
            className="secondary-button empty-state-action"
            onClick={(event) => handleLinkClick(event, '/projects')}
          >
            {isAccessOrMissing ? 'Back to projects' : 'View all projects'}
          </a>
        </div>
      </div>
    )
  }

  if (!project && isLoading) {
    return (
      <div className="shell-page" aria-busy="true" aria-label="Loading project overview">
        <div className="projects-skeleton">
          <div className="projects-skeleton__row" />
          <div className="projects-skeleton__row" />
        </div>
      </div>
    )
  }

  if (!project) return null

  return (
    <div className="shell-page">
      <div className="shell-page__heading projects-page__heading">
        <div>
          <p className="shell-breadcrumb">
            <a href="/projects" onClick={(event) => handleLinkClick(event, '/projects')}>
              Projects
            </a>
            <span>/</span>
            {project.name}
            <span>/</span>
            Overview
          </p>
          <div className="overview-title-row">
            <h1>{project.name}</h1>
            <RoleBadge role={project.role} />
          </div>
          <p className="shell-page__description">
            {project.description || 'No project description provided.'}
          </p>
        </div>

        <a
          href={projectPath(project.id, 'settings')}
          className="secondary-button project-open-link"
          onClick={(event) => handleLinkClick(event, projectPath(project.id, 'settings'))}
        >
          {project.role === 'owner' ? 'Manage settings' : 'View details'}
        </a>
      </div>

      <section className="overview-metadata" aria-label="Project metadata">
        <div className="overview-metadata__item">
          <span className="overview-metadata__label">Your role</span>
          <span className="overview-metadata__value">
            <RoleBadge role={project.role} />
          </span>
        </div>
        <div className="overview-metadata__item">
          <span className="overview-metadata__label">Owner</span>
          <span className="overview-metadata__value">{ownerLabel}</span>
        </div>
        <div className="overview-metadata__item">
          <span className="overview-metadata__label">Members</span>
          <span className="overview-metadata__value tabular-nums">
            {isLoading && members.length === 0 ? '—' : members.length}
          </span>
        </div>
        <div className="overview-metadata__item">
          <span className="overview-metadata__label">Last updated</span>
          <span className="overview-metadata__value tabular-nums" title={formatDateTime(project.updated_at)}>
            {formatDate(project.updated_at)}
          </span>
        </div>
        <div className="overview-metadata__item">
          <span className="overview-metadata__label">Created</span>
          <span className="overview-metadata__value tabular-nums" title={formatDateTime(project.created_at)}>
            {formatDate(project.created_at)}
          </span>
        </div>
      </section>

      <section className="overview-sections" aria-labelledby="workspace-sections-heading">
        <h2 id="workspace-sections-heading" className="section-heading">
          Workspace
        </h2>
        <div className="overview-sections__grid">
          {workspaceSections.map((section) => {
            const href = projectPath(project.id, section.segment)
            return (
              <a
                key={section.segment}
                href={href}
                className="overview-section-card"
                onClick={(event) => handleLinkClick(event, href)}
              >
                <div className="overview-section-card__header">
                  <strong>{section.title}</strong>
                  {chevronRightIcon}
                </div>
                <p>{section.description}</p>
              </a>
            )
          })}
        </div>
      </section>
    </div>
  )
}
