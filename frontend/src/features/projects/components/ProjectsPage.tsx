import { useEffect, useId, useMemo, useState } from 'react'
import type { MouseEvent as ReactMouseEvent } from 'react'
import { useProjects } from '../ProjectsContext'
import type { ProjectRole } from '../api/projectApi'
import { RoleBadge } from './RoleBadge'
import { formatDate, navigate, projectPath } from '../utils'

type RoleFilter = 'all' | ProjectRole
type SortOption = 'updated-desc' | 'updated-asc' | 'name-asc' | 'name-desc' | 'created-desc'

const emptyProjectsIcon = (
  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
    <rect x="3" y="3" width="7" height="7" rx="1" />
    <rect x="14" y="3" width="7" height="7" rx="1" />
    <rect x="3" y="14" width="7" height="7" rx="1" />
    <rect x="14" y="14" width="7" height="7" rx="1" />
  </svg>
)

const searchIcon = (
  <svg className="projects-search-field__icon" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <circle cx="10.8" cy="10.8" r="6.8" />
    <path d="m16 16 4.5 4.5" />
  </svg>
)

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

function readUrlFilters(): { q: string; role: RoleFilter; sort: SortOption } {
  const params = new URLSearchParams(window.location.search)
  const q = params.get('q') ?? ''
  const rawRole = params.get('role')
  const role: RoleFilter = rawRole === 'owner' || rawRole === 'collaborator' ? rawRole : 'all'
  const rawSort = params.get('sort')
  const sort: SortOption =
    rawSort === 'updated-asc' ||
    rawSort === 'name-asc' ||
    rawSort === 'name-desc' ||
    rawSort === 'created-desc'
      ? rawSort
      : 'updated-desc'
  return { q, role, sort }
}

function syncUrlFilters(q: string, role: RoleFilter, sort: SortOption) {
  const params = new URLSearchParams()
  if (q.trim()) params.set('q', q.trim())
  if (role !== 'all') params.set('role', role)
  if (sort !== 'updated-desc') params.set('sort', sort)
  const search = params.toString()
  const nextUrl = `${window.location.pathname}${search ? `?${search}` : ''}`
  if (`${window.location.pathname}${window.location.search}` !== nextUrl) {
    window.history.replaceState({}, '', nextUrl)
  }
}

function handleOpenLink(event: ReactMouseEvent<HTMLAnchorElement>, href: string) {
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

export function ProjectsPage({ onOpenCreate }: { onOpenCreate: () => void }) {
  const { projects, isLoading, error, refreshProjects } = useProjects()
  const isMobile = useIsMobile()
  const initial = useMemo(() => readUrlFilters(), [])
  const [query, setQuery] = useState(initial.q)
  const [roleFilter, setRoleFilter] = useState<RoleFilter>(initial.role)
  const [sortBy, setSortBy] = useState<SortOption>(initial.sort)

  const searchId = useId()
  const roleId = useId()
  const sortId = useId()

  const filteredProjects = useMemo(() => {
    const normalizedQuery = query.trim().toLowerCase()
    const matches = projects.filter((project) => {
      if (roleFilter !== 'all' && project.role !== roleFilter) return false
      if (!normalizedQuery) return true
      const nameMatch = project.name.toLowerCase().includes(normalizedQuery)
      const descMatch = project.description?.toLowerCase().includes(normalizedQuery) ?? false
      return nameMatch || descMatch
    })

    if (sortBy === 'name-asc') {
      return [...matches].sort((a, b) => a.name.localeCompare(b.name))
    }
    if (sortBy === 'name-desc') {
      return [...matches].sort((a, b) => b.name.localeCompare(a.name))
    }

    const withTimestamps = matches.map((project) => ({
      project,
      timestamp: Date.parse(sortBy === 'created-desc' ? project.created_at : project.updated_at),
    }))
    withTimestamps.sort((a, b) =>
      sortBy === 'updated-asc' ? a.timestamp - b.timestamp : b.timestamp - a.timestamp,
    )
    return withTimestamps.map((entry) => entry.project)
  }, [projects, query, roleFilter, sortBy])

  function handleQueryChange(nextQuery: string) {
    setQuery(nextQuery)
    syncUrlFilters(nextQuery, roleFilter, sortBy)
  }

  function handleRoleChange(nextRole: RoleFilter) {
    setRoleFilter(nextRole)
    syncUrlFilters(query, nextRole, sortBy)
  }

  function handleSortChange(nextSort: SortOption) {
    setSortBy(nextSort)
    syncUrlFilters(query, roleFilter, nextSort)
  }

  function clearFilters() {
    setQuery('')
    setRoleFilter('all')
    setSortBy('updated-desc')
    syncUrlFilters('', 'all', 'updated-desc')
  }

  const hasActiveFilters = Boolean(query.trim()) || roleFilter !== 'all'

  return (
    <div className="shell-page">
      <div className="shell-page__heading projects-page__heading">
        <div>
          <h1>Projects</h1>
          <p className="shell-page__description">
            Select a project to manage prompts, experiments, runs, and evaluations.
          </p>
        </div>
        <button type="button" className="primary-button projects-create-btn" onClick={onOpenCreate}>
          Create project
        </button>
      </div>

      {error ? (
        <div className="shell-error projects-error-banner" role="alert">
          <span>{error}</span>
          <button type="button" className="secondary-button" onClick={() => void refreshProjects()}>
            Retry
          </button>
        </div>
      ) : isLoading ? (
        <div className="projects-skeleton" aria-busy="true" aria-label="Loading projects">
          <div className="projects-skeleton__row" />
          <div className="projects-skeleton__row" />
          <div className="projects-skeleton__row" />
        </div>
      ) : projects.length === 0 ? (
        <div className="shell-empty-state shell-empty-state--page">
          <span className="shell-empty-state__icon" aria-hidden="true">
            {emptyProjectsIcon}
          </span>
          <h2>No projects yet</h2>
          <p>Create your first project to start versioning prompts and running evaluations.</p>
          <button
            type="button"
            className="primary-button empty-state-action"
            onClick={onOpenCreate}
          >
            Create project
          </button>
        </div>
      ) : (
        <>
          <div className="projects-toolbar" role="search" aria-label="Filter projects">
            <div className="projects-search-field">
              <label htmlFor={searchId} className="sr-only">
                Search projects
              </label>
              {searchIcon}
              <input
                id={searchId}
                name="projects-search"
                type="search"
                autoComplete="off"
                value={query}
                onChange={(event) => handleQueryChange(event.target.value)}
                placeholder="Search projects…"
              />
            </div>

            <div className="projects-toolbar__controls">
              <div className="projects-select-wrap">
                <label htmlFor={roleId} className="sr-only">
                  Filter by role
                </label>
                <select
                  id={roleId}
                  name="projects-role-filter"
                  value={roleFilter}
                  onChange={(event) => handleRoleChange(event.target.value as RoleFilter)}
                >
                  <option value="all">All roles</option>
                  <option value="owner">Owner</option>
                  <option value="collaborator">Collaborator</option>
                </select>
              </div>

              <div className="projects-select-wrap">
                <label htmlFor={sortId} className="sr-only">
                  Sort projects
                </label>
                <select
                  id={sortId}
                  name="projects-sort"
                  value={sortBy}
                  onChange={(event) => handleSortChange(event.target.value as SortOption)}
                >
                  <option value="updated-desc">Updated (newest)</option>
                  <option value="updated-asc">Updated (oldest)</option>
                  <option value="name-asc">Name (A–Z)</option>
                  <option value="name-desc">Name (Z–A)</option>
                  <option value="created-desc">Created (newest)</option>
                </select>
              </div>
            </div>
          </div>

          {filteredProjects.length === 0 ? (
            <div className="shell-empty-state projects-empty-filter">
              <h2>No matching projects</h2>
              <p>No projects match your current search or role filter.</p>
              {hasActiveFilters && (
                <button
                  type="button"
                  className="secondary-button empty-state-action"
                  onClick={clearFilters}
                >
                  Clear filters
                </button>
              )}
            </div>
          ) : isMobile ? (
            <div className="projects-mobile-list" aria-label="Projects list">
              {filteredProjects.map((project) => {
                const href = projectPath(project.id, 'overview')
                return (
                  <article key={project.id} className="project-mobile-card">
                    <div className="project-mobile-card__top">
                      <a
                        href={href}
                        className="project-cell__link"
                        onClick={(event) => handleOpenLink(event, href)}
                      >
                        {project.name}
                      </a>
                      <RoleBadge role={project.role} />
                    </div>
                    {project.description && (
                      <p className="project-mobile-card__desc">{project.description}</p>
                    )}
                    <div className="project-mobile-card__meta">
                      <span className="tabular-nums">Updated {formatDate(project.updated_at)}</span>
                      <a
                        href={href}
                        className="secondary-button project-open-link"
                        onClick={(event) => handleOpenLink(event, href)}
                      >
                        Open
                      </a>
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
                    <th scope="col">Project</th>
                    <th scope="col">Role</th>
                    <th scope="col">Updated</th>
                    <th scope="col">Created</th>
                    <th scope="col" className="projects-table__actions-col">
                      <span className="sr-only">Actions</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {filteredProjects.map((project) => {
                    const href = projectPath(project.id, 'overview')
                    return (
                      <tr key={project.id}>
                        <td>
                          <div className="project-cell">
                            <a
                              href={href}
                              className="project-cell__link"
                              onClick={(event) => handleOpenLink(event, href)}
                            >
                              {project.name}
                            </a>
                            {project.description && (
                              <p className="project-cell__description">{project.description}</p>
                            )}
                          </div>
                        </td>
                        <td>
                          <RoleBadge role={project.role} />
                        </td>
                        <td className="tabular-nums projects-table__date">
                          {formatDate(project.updated_at)}
                        </td>
                        <td className="tabular-nums projects-table__date">
                          {formatDate(project.created_at)}
                        </td>
                        <td className="projects-table__actions-col">
                          <a
                            href={href}
                            className="secondary-button project-open-link"
                            onClick={(event) => handleOpenLink(event, href)}
                          >
                            Open
                          </a>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </div>
  )
}
