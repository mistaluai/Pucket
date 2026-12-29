import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react'
import type { CSSProperties, KeyboardEvent as ReactKeyboardEvent } from 'react'
import { createPortal } from 'react-dom'
import { SelectMenu } from '../../../components/ui/SelectMenu'
import { ToggleSwitch } from '../../../components/ui/ToggleSwitch'
import { ApiError } from '../../../lib/api/client'
import { useAuth } from '../../auth/AuthContext'
import { readSessionToken } from '../../auth/sessionStorage'
import type { Project } from '../../projects/api/projectApi'
import { formatDateTime, navigate, projectPath } from '../../projects/utils'
import { evaluationApi } from '../api/evaluationApi'
import type { EvaluationSchema } from '../api/evaluationApi'
import {
  evaluationDetailPath,
  handleClientNavigation,
  summarizeSchemaFields,
} from '../utils'
import { ArchiveEvaluationDialog } from './ArchiveEvaluationDialog'
import { EvaluationSchemaDialog } from './EvaluationSchemaDialog'
import type { EvaluationSchemaDialogMode } from './EvaluationSchemaDialog'

type SortOption = 'updated-desc' | 'updated-asc' | 'name-asc' | 'name-desc' | 'version-desc'

const LIMIT_OPTIONS = [20, 50, 100] as const

const SORT_OPTIONS = [
  { value: 'updated-desc', label: 'Updated (newest)' },
  { value: 'updated-asc', label: 'Updated (oldest)' },
  { value: 'name-asc', label: 'Name (A–Z)' },
  { value: 'name-desc', label: 'Name (Z–A)' },
  { value: 'version-desc', label: 'Latest version' },
] as const

const LIMIT_SELECT_OPTIONS = LIMIT_OPTIONS.map((size) => ({
  value: String(size),
  label: String(size),
}))

const searchIcon = (
  <svg
    className="projects-search-field__icon"
    width="15"
    height="15"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    strokeWidth="1.8"
    strokeLinecap="round"
    strokeLinejoin="round"
    aria-hidden="true"
  >
    <circle cx="10.8" cy="10.8" r="6.8" />
    <path d="m16 16 4.5 4.5" />
  </svg>
)

const moreIcon = (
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
    <circle cx="12" cy="5" r="1.2" fill="currentColor" />
    <circle cx="12" cy="12" r="1.2" fill="currentColor" />
    <circle cx="12" cy="19" r="1.2" fill="currentColor" />
  </svg>
)

const emptyEvaluationsIcon = (
  <svg
    width="20"
    height="20"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    strokeWidth="1.8"
    strokeLinecap="round"
    strokeLinejoin="round"
    aria-hidden="true"
  >
    <path d="M12 3 5 6v5c0 4.4 3 8.4 7 10 4-1.6 7-5.6 7-10V6z" />
    <path d="m9 12 2 2 4-4" />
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

function readUrlState(): {
  limit: number
  includeArchived: boolean
  q: string
  sort: SortOption
} {
  const params = new URLSearchParams(window.location.search)
  const rawLimit = Number(params.get('limit'))
  const limit = LIMIT_OPTIONS.includes(rawLimit as (typeof LIMIT_OPTIONS)[number])
    ? rawLimit
    : 50
  const includeArchived = params.get('archived') === 'true'
  const q = params.get('q') ?? ''
  const rawSort = params.get('sort') as SortOption | null
  const validSorts: SortOption[] = [
    'updated-desc',
    'updated-asc',
    'name-asc',
    'name-desc',
    'version-desc',
  ]
  const sort = rawSort && validSorts.includes(rawSort) ? rawSort : 'updated-desc'
  return { limit, includeArchived, q, sort }
}

function writeUrlState(state: {
  limit: number
  includeArchived: boolean
  q: string
  sort: SortOption
}) {
  const params = new URLSearchParams()
  if (state.limit !== 50) params.set('limit', String(state.limit))
  if (state.includeArchived) params.set('archived', 'true')
  if (state.q.trim()) params.set('q', state.q.trim())
  if (state.sort !== 'updated-desc') params.set('sort', state.sort)
  const query = params.toString()
  const target = `${window.location.pathname}${query ? `?${query}` : ''}`
  if (`${window.location.pathname}${window.location.search}` !== target) {
    window.history.replaceState({}, '', target)
  }
}

function SchemaStatusBadge({ archivedAt }: { archivedAt: string | null }) {
  if (archivedAt) {
    return <span className="evals-status-badge evals-status-badge--archived">Archived</span>
  }
  return <span className="evals-status-badge evals-status-badge--active">Active</span>
}

function RowActionsMenu({
  projectId,
  schema,
  isBusy,
  onNewVersion,
  onEdit,
  onArchive,
  onRestore,
}: {
  projectId: string
  schema: EvaluationSchema
  isBusy: boolean
  onNewVersion: () => void
  onEdit: () => void
  onArchive: () => void
  onRestore: () => void
}) {
  const [open, setOpen] = useState(false)
  const [menuStyle, setMenuStyle] = useState<CSSProperties>({})
  const wrapRef = useRef<HTMLDivElement>(null)
  const buttonRef = useRef<HTMLButtonElement>(null)
  const popoverRef = useRef<HTMLDivElement>(null)
  const detailHref = evaluationDetailPath(projectId, schema.id)

  useEffect(() => {
    if (!open) return
    const updatePosition = () => {
      const rect = buttonRef.current?.getBoundingClientRect()
      if (!rect) return
      const viewportHeight = window.innerHeight
      const estimatedHeight = 148
      const openUpward =
        rect.bottom + estimatedHeight > viewportHeight - 12 && rect.top > estimatedHeight
      setMenuStyle({
        position: 'fixed',
        top: openUpward ? Math.max(8, rect.top - 6) : Math.min(viewportHeight - 12, rect.bottom + 6),
        right: Math.max(8, window.innerWidth - rect.right),
        transform: openUpward ? 'translateY(-100%)' : undefined,
        zIndex: 80,
      })
    }
    updatePosition()

    const onPointerDown = (event: MouseEvent) => {
      const target = event.target as Node
      if (wrapRef.current?.contains(target) || popoverRef.current?.contains(target)) {
        return
      }
      setOpen(false)
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setOpen(false)
        buttonRef.current?.focus()
      }
    }
    window.addEventListener('mousedown', onPointerDown)
    window.addEventListener('keydown', onKeyDown)
    window.addEventListener('resize', updatePosition)
    window.addEventListener('scroll', updatePosition, true)
    return () => {
      window.removeEventListener('mousedown', onPointerDown)
      window.removeEventListener('keydown', onKeyDown)
      window.removeEventListener('resize', updatePosition)
      window.removeEventListener('scroll', updatePosition, true)
    }
  }, [open])

  useEffect(() => {
    if (!open) return
    const firstItem = popoverRef.current?.querySelector<HTMLElement>('[role="menuitem"]')
    firstItem?.focus()
  }, [open])

  function handleMenuKeyDown(event: ReactKeyboardEvent<HTMLDivElement>) {
    const items = Array.from(
      popoverRef.current?.querySelectorAll<HTMLElement>('[role="menuitem"]') ?? [],
    )
    if (items.length === 0) return
    const currentIndex = items.indexOf(document.activeElement as HTMLElement)
    if (event.key === 'ArrowDown') {
      event.preventDefault()
      items[(currentIndex + 1) % items.length]?.focus()
    } else if (event.key === 'ArrowUp') {
      event.preventDefault()
      items[(currentIndex - 1 + items.length) % items.length]?.focus()
    } else if (event.key === 'Home') {
      event.preventDefault()
      items[0]?.focus()
    } else if (event.key === 'End') {
      event.preventDefault()
      items[items.length - 1]?.focus()
    }
  }

  return (
    <div className="action-menu-wrap" ref={wrapRef}>
      <button
        ref={buttonRef}
        type="button"
        className="shell-icon-button"
        aria-label={`Actions for ${schema.name}`}
        aria-expanded={open}
        aria-haspopup="menu"
        disabled={isBusy}
        onClick={() => setOpen((prev) => !prev)}
      >
        {moreIcon}
      </button>
      {open &&
        createPortal(
          <div
            ref={popoverRef}
            className="action-menu"
            role="menu"
            style={menuStyle}
            onKeyDown={handleMenuKeyDown}
          >
            <a
              href={detailHref}
              role="menuitem"
              className="action-menu__item"
              onClick={(event) => {
                setOpen(false)
                handleClientNavigation(event, detailHref)
              }}
            >
              View details
            </a>
            {!schema.archived_at ? (
              <>
                <button
                  type="button"
                  role="menuitem"
                  className="action-menu__item"
                  onClick={() => {
                    setOpen(false)
                    onNewVersion()
                  }}
                >
                  New version
                </button>
                <button
                  type="button"
                  role="menuitem"
                  className="action-menu__item"
                  onClick={() => {
                    setOpen(false)
                    onEdit()
                  }}
                >
                  Edit schema
                </button>
                <div className="action-menu__divider" />
                <button
                  type="button"
                  role="menuitem"
                  className="action-menu__item action-menu__item--danger"
                  onClick={() => {
                    setOpen(false)
                    onArchive()
                  }}
                >
                  Archive schema
                </button>
              </>
            ) : (
              <>
                <div className="action-menu__divider" />
                <button
                  type="button"
                  role="menuitem"
                  className="action-menu__item"
                  onClick={() => {
                    setOpen(false)
                    onRestore()
                  }}
                >
                  Restore schema
                </button>
              </>
            )}
          </div>,
          document.body,
        )}
    </div>
  )
}

export function EvaluationsPage({
  projectId,
  project,
}: {
  projectId: string
  project: Project | null
}) {
  const { logout } = useAuth()
  const isMobile = useIsMobile()
  const searchInputId = useId()
  const initialUrl = useMemo(() => readUrlState(), [])

  const [limit, setLimit] = useState(initialUrl.limit)
  const [includeArchived, setIncludeArchived] = useState(initialUrl.includeArchived)
  const [searchInput, setSearchInput] = useState(initialUrl.q)
  const [debouncedQuery, setDebouncedQuery] = useState(initialUrl.q)
  const [sortBy, setSortBy] = useState<SortOption>(initialUrl.sort)

  const [schemas, setSchemas] = useState<EvaluationSchema[]>([])
  const [nextCursor, setNextCursor] = useState<string | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const [isLoadingMore, setIsLoadingMore] = useState(false)
  const [error, setError] = useState('')
  const [actionMessage, setActionMessage] = useState('')

  const [createOpen, setCreateOpen] = useState(false)
  const [editingSchema, setEditingSchema] = useState<{
    schema: EvaluationSchema
    mode: EvaluationSchemaDialogMode
  } | null>(null)
  const [archivingSchema, setArchivingSchema] = useState<EvaluationSchema | null>(null)
  const [restoringId, setRestoringId] = useState<string | null>(null)

  const abortRef = useRef<AbortController | null>(null)
  const prevProjectIdRef = useRef(projectId)

  useEffect(() => {
    if (prevProjectIdRef.current === projectId) return
    prevProjectIdRef.current = projectId
    const nextUrl = readUrlState()
    setLimit(nextUrl.limit)
    setIncludeArchived(nextUrl.includeArchived)
    setSearchInput(nextUrl.q)
    setDebouncedQuery(nextUrl.q)
    setSortBy(nextUrl.sort)
  }, [projectId])

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedQuery(searchInput)
    }, 150)
    return () => window.clearTimeout(timer)
  }, [searchInput])

  useEffect(() => {
    writeUrlState({
      limit,
      includeArchived,
      q: debouncedQuery,
      sort: sortBy,
    })
  }, [limit, includeArchived, debouncedQuery, sortBy])

  const loadSchemas = useCallback(
    async (cursor: string | null = null, append = false) => {
      if (!append) {
        abortRef.current?.abort()
        const controller = new AbortController()
        abortRef.current = controller
        setIsLoading(true)
        setError('')
        try {
          const token = readSessionToken()
          if (!token) {
            logout()
            return
          }
          const response = await evaluationApi.listSchemas(
            projectId,
            { includeArchived, limit },
            token,
            controller.signal,
          )
          setSchemas(response.items)
          setNextCursor(response.next_cursor)
        } catch (err: unknown) {
          if (err instanceof DOMException && err.name === 'AbortError') return
          if (err instanceof ApiError) {
            if (err.status === 401) {
              logout()
              return
            }
            setError(err.message)
          } else {
            setError('Unable to load evaluation schemas. Try again.')
          }
        } finally {
          setIsLoading(false)
        }
        return
      }

      if (!cursor) return
      setIsLoadingMore(true)
      setError('')
      try {
        const token = readSessionToken()
        if (!token) {
          logout()
          return
        }
        const response = await evaluationApi.listSchemas(
          projectId,
          { includeArchived, limit, cursor },
          token,
        )
        setSchemas((prev) => {
          const seen = new Set(prev.map((item) => item.id))
          const merged = [...prev]
          for (const item of response.items) {
            if (!seen.has(item.id)) merged.push(item)
          }
          return merged
        })
        setNextCursor(response.next_cursor)
      } catch (err: unknown) {
        if (err instanceof ApiError) {
          if (err.status === 401) {
            logout()
            return
          }
          setError(err.message)
        } else {
          setError('Unable to load more evaluation schemas. Try again.')
        }
      } finally {
        setIsLoadingMore(false)
      }
    },
    [projectId, includeArchived, limit, logout],
  )

  useEffect(() => {
    setSchemas([])
    setNextCursor(null)
    setError('')
    setActionMessage('')
    setEditingSchema(null)
    setArchivingSchema(null)
    void loadSchemas(null, false)
    return () => {
      abortRef.current?.abort()
    }
  }, [loadSchemas])

  const filteredSchemas = useMemo(() => {
    const query = debouncedQuery.trim().toLowerCase()
    const filtered = query
      ? schemas.filter((item) => item.name.toLowerCase().includes(query))
      : [...schemas]

    filtered.sort((a, b) => {
      switch (sortBy) {
        case 'updated-asc':
          return a.updated_at.localeCompare(b.updated_at)
        case 'name-asc':
          return a.name.localeCompare(b.name)
        case 'name-desc':
          return b.name.localeCompare(a.name)
        case 'version-desc':
          return b.latest_version - a.latest_version || b.updated_at.localeCompare(a.updated_at)
        case 'updated-desc':
        default:
          return b.updated_at.localeCompare(a.updated_at)
      }
    })
    return filtered
  }, [schemas, debouncedQuery, sortBy])

  const hasActiveFilters = Boolean(debouncedQuery.trim()) || includeArchived

  function clearFilters() {
    setSearchInput('')
    setDebouncedQuery('')
    setIncludeArchived(false)
  }

  async function handleRestore(schema: EvaluationSchema) {
    if (restoringId) return
    const token = readSessionToken()
    if (!token) {
      logout()
      return
    }
    setRestoringId(schema.id)
    setError('')
    try {
      const restored = await evaluationApi.restoreSchema(projectId, schema.id, token)
      setSchemas((prev) =>
        prev.map((item) => (item.id === restored.id ? restored : item)),
      )
      setActionMessage(`Restored "${restored.name}".`)
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        if (err.status === 401) {
          logout()
          return
        }
        setError(err.message)
      } else {
        setError('Unable to restore evaluation schema. Try again.')
      }
    } finally {
      setRestoringId(null)
    }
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
            Evaluations
          </p>
          <h1>Evaluations</h1>
          <p className="shell-page__description">
            Define evaluation schemas and inspect recorded prompt run scores for{' '}
            {project?.name ?? 'this project'}.
          </p>
        </div>

        <button
          type="button"
          className="primary-button"
          onClick={() => setCreateOpen(true)}
        >
          Create evaluation schema
        </button>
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

      {error && (
        <div className="projects-error-banner" role="alert">
          <span>{error}</span>
          <button
            type="button"
            className="secondary-button"
            onClick={() => void loadSchemas(null, false)}
          >
            Retry
          </button>
        </div>
      )}

      <div className="projects-toolbar">
        <div className="projects-search-field">
          {searchIcon}
          <label htmlFor={searchInputId} className="sr-only">
            Search evaluation schemas
          </label>
          <input
            id={searchInputId}
            type="search"
            value={searchInput}
            placeholder="Search schemas by name…"
            aria-label="Search evaluation schemas"
            onChange={(event) => setSearchInput(event.target.value)}
          />
          {searchInput && (
            <button
              type="button"
              className="evals-search-clear"
              aria-label="Clear search"
              onClick={() => {
                setSearchInput('')
                setDebouncedQuery('')
              }}
            >
              Clear
            </button>
          )}
        </div>

        <div className="projects-toolbar__controls">
          <ToggleSwitch
            label="Include archived"
            checked={includeArchived}
            onChange={setIncludeArchived}
          />
          <SelectMenu
            label="Sort"
            value={sortBy}
            options={SORT_OPTIONS}
            onChange={(val) => setSortBy(val as SortOption)}
            compact
          />
          <SelectMenu
            label="Per page"
            value={String(limit)}
            options={LIMIT_SELECT_OPTIONS}
            onChange={(val) => setLimit(Number(val))}
            compact
          />
        </div>
      </div>

      {isLoading ? (
        <div className="projects-skeleton" aria-busy="true" aria-label="Loading evaluations">
          <div className="projects-skeleton__row" />
          <div className="projects-skeleton__row" />
          <div className="projects-skeleton__row" />
        </div>
      ) : schemas.length === 0 ? (
        hasActiveFilters ? (
          <div className="projects-empty-filter">
            <h2>No matching evaluation schemas</h2>
            <p>
              No evaluation schemas match your current filters. Clear filters to view
              active schemas.
            </p>
            <button type="button" className="secondary-button" onClick={clearFilters}>
              Clear filters
            </button>
          </div>
        ) : (
          <div className="shell-empty-state">
            <span className="shell-empty-state__icon">{emptyEvaluationsIcon}</span>
            <h2>No evaluation schemas yet</h2>
            <p>
              Create an evaluation schema to define score metrics and track prompt run
              quality.
            </p>
            <button
              type="button"
              className="primary-button empty-state-action"
              onClick={() => setCreateOpen(true)}
            >
              Create evaluation schema
            </button>
          </div>
        )
      ) : filteredSchemas.length === 0 ? (
        <div className="projects-empty-filter">
          <h2>No schemas match &ldquo;{debouncedQuery}&rdquo;</h2>
          <p>Try a different search term or clear your active filters.</p>
          <button type="button" className="secondary-button" onClick={clearFilters}>
            Clear filters
          </button>
        </div>
      ) : isMobile ? (
        <div className="prompts-mobile-list">
          {filteredSchemas.map((schema) => {
            const href = evaluationDetailPath(projectId, schema.id)
            return (
              <article
                key={schema.id}
                className="prompts-mobile-card prompts-table__row"
                onClick={(event) => {
                  const target = event.target as HTMLElement
                  if (target.closest('a, button, input, select, [role="menu"]')) return
                  if (window.getSelection()?.toString()) return
                  if (event.metaKey || event.ctrlKey) {
                    window.open(href, '_blank', 'noopener,noreferrer')
                    return
                  }
                  navigate(href)
                }}
              >
                <div className="prompts-mobile-card__top">
                  <div className="prompts-mobile-card__title">
                    <a
                      href={href}
                      className="prompts-name-link font-mono"
                      onClick={(event) => handleClientNavigation(event, href)}
                    >
                      {schema.name}
                    </a>
                    <SchemaStatusBadge archivedAt={schema.archived_at} />
                  </div>
                  <RowActionsMenu
                    projectId={projectId}
                    schema={schema}
                    isBusy={restoringId === schema.id}
                    onNewVersion={() => setEditingSchema({ schema, mode: 'new-version' })}
                    onEdit={() => setEditingSchema({ schema, mode: 'edit' })}
                    onArchive={() => setArchivingSchema(schema)}
                    onRestore={() => void handleRestore(schema)}
                  />
                </div>
                <p className="evals-mobile-fields">{summarizeSchemaFields(schema.fields)}</p>
                <div className="prompts-mobile-card__meta">
                  <span className="font-mono">v{schema.latest_version}</span>
                  <span>Updated {formatDateTime(schema.updated_at)}</span>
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
                <th>Schema name</th>
                <th>Fields</th>
                <th>Status</th>
                <th className="evals-col-numeric">Latest version</th>
                <th>Updated</th>
                <th className="projects-table__actions-col">
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {filteredSchemas.map((schema) => {
                const href = evaluationDetailPath(projectId, schema.id)
                return (
                  <tr
                    key={schema.id}
                    className="prompts-table__row"
                    onClick={(event) => {
                      const target = event.target as HTMLElement
                      if (target.closest('a, button, input, select, [role="menu"]')) return
                      if (window.getSelection()?.toString()) return
                      if (event.metaKey || event.ctrlKey) {
                        window.open(href, '_blank', 'noopener,noreferrer')
                        return
                      }
                      navigate(href)
                    }}
                  >
                    <td>
                      <a
                        href={href}
                        className="prompts-name-link font-mono"
                        onClick={(event) => handleClientNavigation(event, href)}
                      >
                        {schema.name}
                      </a>
                    </td>
                    <td className="evals-fields-cell">
                      {summarizeSchemaFields(schema.fields)}
                    </td>
                    <td>
                      <SchemaStatusBadge archivedAt={schema.archived_at} />
                    </td>
                    <td className="evals-col-numeric font-mono">
                      v{schema.latest_version}
                    </td>
                    <td className="projects-table__date">
                      {formatDateTime(schema.updated_at)}
                    </td>
                    <td className="projects-table__actions-col">
                      <RowActionsMenu
                        projectId={projectId}
                        schema={schema}
                        isBusy={restoringId === schema.id}
                        onNewVersion={() => setEditingSchema({ schema, mode: 'new-version' })}
                        onEdit={() => setEditingSchema({ schema, mode: 'edit' })}
                        onArchive={() => setArchivingSchema(schema)}
                        onRestore={() => void handleRestore(schema)}
                      />
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}

      {!isLoading && schemas.length > 0 && (
        <div className="evals-pagination-bar">
          <span className="evals-pagination-bar__info">
            Showing {filteredSchemas.length} of {schemas.length} loaded schema
            {schemas.length === 1 ? '' : 's'}
            {nextCursor ? ' (more available)' : ''}
          </span>
          {nextCursor && (
            <button
              type="button"
              className="secondary-button"
              disabled={isLoadingMore}
              onClick={() => void loadSchemas(nextCursor, true)}
            >
              {isLoadingMore ? 'Loading…' : 'Load more'}
            </button>
          )}
        </div>
      )}

      <EvaluationSchemaDialog
        projectId={projectId}
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        onSaved={(created) => {
          setActionMessage(`Created evaluation schema "${created.name}".`)
          navigate(evaluationDetailPath(projectId, created.id))
        }}
      />

      <EvaluationSchemaDialog
        projectId={projectId}
        open={Boolean(editingSchema)}
        mode={editingSchema?.mode ?? 'edit'}
        schema={editingSchema?.schema ?? null}
        onClose={() => setEditingSchema(null)}
        onSaved={(updated) => {
          setSchemas((prev) =>
            prev.map((item) => (item.id === updated.id ? updated : item)),
          )
          setActionMessage(
            editingSchema?.mode === 'new-version'
              ? `Created v${updated.latest_version} for "${updated.name}".`
              : `Updated "${updated.name}" (v${updated.latest_version}).`,
          )
        }}
      />

      <ArchiveEvaluationDialog
        projectId={projectId}
        schema={archivingSchema}
        onClose={() => setArchivingSchema(null)}
        onArchived={(schemaId, archivedAt) => {
          setSchemas((prev) =>
            includeArchived
              ? prev.map((item) =>
                  item.id === schemaId ? { ...item, archived_at: archivedAt } : item,
                )
              : prev.filter((item) => item.id !== schemaId),
          )
          setActionMessage('Archived evaluation schema.')
        }}
      />
    </div>
  )
}
