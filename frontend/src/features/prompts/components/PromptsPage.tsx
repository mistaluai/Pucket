import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react'
import type { CSSProperties, KeyboardEvent as ReactKeyboardEvent, MouseEvent as ReactMouseEvent } from 'react'
import { createPortal } from 'react-dom'
import { SelectMenu } from '../../../components/ui/SelectMenu'
import { ToggleSwitch } from '../../../components/ui/ToggleSwitch'
import { ApiError } from '../../../lib/api/client'
import { useAuth } from '../../auth/AuthContext'
import { readSessionToken } from '../../auth/sessionStorage'
import type { Project } from '../../projects/api/projectApi'
import { formatDateTime, navigate, projectPath } from '../../projects/utils'
import { promptApi } from '../api/promptApi'
import type { PaginationMeta, PromptDetail, PromptSummary } from '../api/promptApi'
import { promptPath } from '../utils'
import { ArchivePromptDialog } from './ArchivePromptDialog'
import { CreatePromptDialog } from './CreatePromptDialog'
import { PromptLabelBadge } from './PromptLabelBadge'

type SortOption = 'updated-desc' | 'updated-asc' | 'name-asc' | 'name-desc' | 'version-desc'

const PAGE_SIZE_OPTIONS = [10, 20, 50] as const

const SORT_OPTIONS = [
  { value: 'updated-desc', label: 'Updated (newest)' },
  { value: 'updated-asc', label: 'Updated (oldest)' },
  { value: 'name-asc', label: 'Name (A–Z)' },
  { value: 'name-desc', label: 'Name (Z–A)' },
  { value: 'version-desc', label: 'Latest version' },
] as const

const PAGE_SIZE_SELECT_OPTIONS = PAGE_SIZE_OPTIONS.map((size) => ({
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

const emptyPromptsIcon = (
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
    <path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v15H6.5A2.5 2.5 0 0 0 4 20.5Z" />
    <path d="M4 5.5v15M8 7h8M8 11h8" />
  </svg>
)

const copyIcon = (
  <svg
    width="13"
    height="13"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    strokeWidth="1.8"
    strokeLinecap="round"
    strokeLinejoin="round"
    aria-hidden="true"
  >
    <rect x="9" y="9" width="13" height="13" rx="2" />
    <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1" />
  </svg>
)

const checkIcon = (
  <svg
    width="13"
    height="13"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    strokeWidth="2"
    strokeLinecap="round"
    strokeLinejoin="round"
    aria-hidden="true"
  >
    <path d="m5 12 5 5L20 7" />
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

function readUrlState(): {
  page: number
  pageSize: number
  includeArchived: boolean
  q: string
  label: string
  sort: SortOption
} {
  const params = new URLSearchParams(window.location.search)
  const rawPage = Number.parseInt(params.get('page') ?? '1', 10)
  const page = Number.isFinite(rawPage) && rawPage >= 1 ? rawPage : 1

  const rawPageSize = Number.parseInt(params.get('page_size') ?? '20', 10)
  const pageSize = PAGE_SIZE_OPTIONS.includes(rawPageSize as (typeof PAGE_SIZE_OPTIONS)[number])
    ? rawPageSize
    : 20

  const includeArchived = params.get('include_archived') === 'true'
  const q = params.get('q') ?? ''
  const label = params.get('label') ?? 'all'
  const rawSort = params.get('sort')
  const sort: SortOption =
    rawSort === 'updated-asc' ||
    rawSort === 'name-asc' ||
    rawSort === 'name-desc' ||
    rawSort === 'version-desc'
      ? rawSort
      : 'updated-desc'

  return { page, pageSize, includeArchived, q, label, sort }
}

function syncUrlState(state: {
  page: number
  pageSize: number
  includeArchived: boolean
  q: string
  label: string
  sort: SortOption
}) {
  const params = new URLSearchParams()
  if (state.page > 1) params.set('page', String(state.page))
  if (state.pageSize !== 20) params.set('page_size', String(state.pageSize))
  if (state.includeArchived) params.set('include_archived', 'true')
  if (state.q.trim()) params.set('q', state.q.trim())
  if (state.label !== 'all') params.set('label', state.label)
  if (state.sort !== 'updated-desc') params.set('sort', state.sort)

  const search = params.toString()
  const nextUrl = `${window.location.pathname}${search ? `?${search}` : ''}`
  if (`${window.location.pathname}${window.location.search}` !== nextUrl) {
    window.history.replaceState({}, '', nextUrl)
  }
}

function PromptActionMenu({
  projectId,
  prompt,
  copiedName,
  onCopyName,
  onArchive,
}: {
  projectId: string
  prompt: PromptSummary
  copiedName: string | null
  onCopyName: (name: string) => void
  onArchive: (prompt: PromptSummary) => void
}) {
  const [open, setOpen] = useState(false)
  const [menuStyle, setMenuStyle] = useState<CSSProperties>({})
  const wrapRef = useRef<HTMLDivElement>(null)
  const triggerRef = useRef<HTMLButtonElement>(null)
  const menuRef = useRef<HTMLDivElement>(null)
  const detailHref = promptPath(projectId, prompt.name)

  const updatePosition = useCallback(() => {
    const rect = triggerRef.current?.getBoundingClientRect()
    if (!rect) return
    const right = Math.max(8, window.innerWidth - rect.right)
    const spaceBelow = window.innerHeight - rect.bottom
    if (spaceBelow < 180 && rect.top > 180) {
      setMenuStyle({
        position: 'fixed',
        bottom: `${window.innerHeight - rect.top + 4}px`,
        right: `${right}px`,
      })
    } else {
      setMenuStyle({
        position: 'fixed',
        top: `${rect.bottom + 4}px`,
        right: `${right}px`,
      })
    }
  }, [])

  useEffect(() => {
    if (!open) return
    updatePosition()

    const onPointerDown = (event: MouseEvent) => {
      const target = event.target as Node
      if (
        wrapRef.current &&
        !wrapRef.current.contains(target) &&
        (!menuRef.current || !menuRef.current.contains(target))
      ) {
        setOpen(false)
      }
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setOpen(false)
        triggerRef.current?.focus()
      }
    }
    const onViewportChange = () => updatePosition()

    window.addEventListener('mousedown', onPointerDown)
    window.addEventListener('keydown', onKeyDown)
    window.addEventListener('resize', onViewportChange)
    window.addEventListener('scroll', onViewportChange, true)
    return () => {
      window.removeEventListener('mousedown', onPointerDown)
      window.removeEventListener('keydown', onKeyDown)
      window.removeEventListener('resize', onViewportChange)
      window.removeEventListener('scroll', onViewportChange, true)
    }
  }, [open, updatePosition])

  const handleMenuKeyDown = (event: ReactKeyboardEvent<HTMLDivElement>) => {
    const items = Array.from(
      menuRef.current?.querySelectorAll<HTMLElement>('[role="menuitem"]') ?? [],
    )
    if (items.length === 0) return
    const currentIdx = items.indexOf(document.activeElement as HTMLElement)

    if (event.key === 'ArrowDown') {
      event.preventDefault()
      items[(currentIdx + 1) % items.length]?.focus()
    } else if (event.key === 'ArrowUp') {
      event.preventDefault()
      items[(currentIdx - 1 + items.length) % items.length]?.focus()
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
        ref={triggerRef}
        type="button"
        className="shell-icon-button"
        aria-label={`Actions for ${prompt.name}`}
        aria-expanded={open}
        aria-haspopup="menu"
        onClick={() => setOpen((prev) => !prev)}
      >
        {moreIcon}
      </button>
      {open &&
        createPortal(
          <div
            className="action-menu"
            role="menu"
            ref={menuRef}
            style={menuStyle}
            onKeyDown={handleMenuKeyDown}
          >
            <a
              href={detailHref}
              role="menuitem"
              className="action-menu__item"
              onClick={(event) => {
                handleOpenLink(event, detailHref)
                setOpen(false)
              }}
            >
              Open details
            </a>
            <button
              type="button"
              role="menuitem"
              className="action-menu__item"
              onClick={() => {
                onCopyName(prompt.name)
                setOpen(false)
              }}
            >
              {copiedName === prompt.name ? 'Copied name' : 'Copy prompt name'}
            </button>
            {!prompt.archived && (
              <>
                <div className="action-menu__divider" />
                <button
                  type="button"
                  role="menuitem"
                  className="action-menu__item action-menu__item--danger"
                  onClick={() => {
                    setOpen(false)
                    onArchive(prompt)
                  }}
                >
                  Archive prompt
                </button>
              </>
            )}
          </div>,
          document.body,
        )}
    </div>
  )
}

function PromptLabelsCell({
  labels,
  activeLabel,
  onSelectLabel,
}: {
  labels: Record<string, number>
  activeLabel: string
  onSelectLabel: (label: string) => void
}) {
  const [overflowOpen, setOverflowOpen] = useState(false)
  const overflowWrapRef = useRef<HTMLDivElement>(null)

  const entries = Object.entries(labels).sort(([a], [b]) => {
    if (a === 'production') return -1
    if (b === 'production') return 1
    return a.localeCompare(b)
  })

  useEffect(() => {
    if (!overflowOpen) return
    const onPointerDown = (event: MouseEvent) => {
      if (overflowWrapRef.current && !overflowWrapRef.current.contains(event.target as Node)) {
        setOverflowOpen(false)
      }
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOverflowOpen(false)
    }
    window.addEventListener('mousedown', onPointerDown)
    window.addEventListener('keydown', onKeyDown)
    return () => {
      window.removeEventListener('mousedown', onPointerDown)
      window.removeEventListener('keydown', onKeyDown)
    }
  }, [overflowOpen])

  if (entries.length === 0) {
    return <span className="prompts-muted">—</span>
  }

  const visible = entries.slice(0, 3)
  const hidden = entries.slice(3)

  return (
    <div className="prompt-labels-group">
      {visible.map(([key, version]) => (
        <PromptLabelBadge
          key={key}
          label={key}
          version={version}
          active={activeLabel === key}
          onClick={() => onSelectLabel(key)}
        />
      ))}
      {hidden.length > 0 && (
        <div className="prompt-label-overflow-wrap" ref={overflowWrapRef}>
          <button
            type="button"
            className="prompt-label-overflow"
            aria-expanded={overflowOpen}
            aria-label={`Show ${hidden.length} more labels`}
            onClick={(event) => {
              event.stopPropagation()
              setOverflowOpen((prev) => !prev)
            }}
          >
            +{hidden.length}
          </button>
          {overflowOpen && (
            <div className="prompt-label-overflow-popover" role="region" aria-label="More labels">
              {hidden.map(([key, version]) => (
                <PromptLabelBadge
                  key={key}
                  label={key}
                  version={version}
                  active={activeLabel === key}
                  onClick={() => {
                    onSelectLabel(key)
                    setOverflowOpen(false)
                  }}
                />
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  )
}

export function PromptsPage({
  projectId,
  project,
}: {
  projectId: string
  project: Project | null
}) {
  const { logout } = useAuth()
  const isMobile = useIsMobile()
  const initial = useMemo(() => readUrlState(), [])

  const [page, setPage] = useState(initial.page)
  const [pageSize, setPageSize] = useState(initial.pageSize)
  const [includeArchived, setIncludeArchived] = useState(initial.includeArchived)
  const [query, setQuery] = useState(initial.q)
  const [labelFilter, setLabelFilter] = useState(initial.label)
  const [sortBy, setSortBy] = useState<SortOption>(initial.sort)

  const [prompts, setPrompts] = useState<PromptSummary[]>([])
  const [pagination, setPagination] = useState<PaginationMeta | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const [isRefetching, setIsRefetching] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [refreshTick, setRefreshTick] = useState(0)

  const [createOpen, setCreateOpen] = useState(false)
  const [archiveTarget, setArchiveTarget] = useState<PromptSummary | null>(null)
  const [copiedName, setCopiedName] = useState<string | null>(null)
  const [statusMessage, setStatusMessage] = useState('')

  const searchId = useId()
  const prevProjectIdRef = useRef(projectId)
  const hasLoadedRef = useRef(false)

  // Reset state immediately when switching projects to prevent stale data leaks.
  useEffect(() => {
    if (prevProjectIdRef.current !== projectId) {
      prevProjectIdRef.current = projectId
      hasLoadedRef.current = false
      const urlState = readUrlState()
      setPrompts([])
      setPagination(null)
      setError(null)
      setIsLoading(true)
      setPage(urlState.page)
      setPageSize(urlState.pageSize)
      setIncludeArchived(urlState.includeArchived)
      setQuery(urlState.q)
      setLabelFilter(urlState.label)
      setSortBy(urlState.sort)
      setArchiveTarget(null)
      setStatusMessage('')
    }
  }, [projectId])

  useEffect(() => {
    const token = readSessionToken()
    if (!token) {
      setPrompts([])
      setIsLoading(false)
      return
    }

    const controller = new AbortController()
    if (hasLoadedRef.current) {
      setIsRefetching(true)
    } else {
      setIsLoading(true)
    }
    setError(null)

    promptApi
      .list(
        projectId,
        { page, pageSize, includeArchived },
        token,
        controller.signal,
      )
      .then(
        (response) => {
          hasLoadedRef.current = true
          setPrompts(response.items)
          setPagination(response.pagination)
          setIsLoading(false)
          setIsRefetching(false)
        },
        (err: unknown) => {
          if (err instanceof DOMException && err.name === 'AbortError') return
          if (err instanceof ApiError) {
            if (err.status === 401) {
              logout()
              return
            }
            setError(err.message)
          } else {
            setError('Prompts could not be loaded. Check your connection and try again.')
          }
          setIsLoading(false)
          setIsRefetching(false)
        },
      )

    return () => controller.abort()
  }, [projectId, page, pageSize, includeArchived, refreshTick, logout])

  const updateUrl = useCallback(
    (
      overrides: Partial<{
        page: number
        pageSize: number
        includeArchived: boolean
        q: string
        label: string
        sort: SortOption
      }>,
    ) => {
      syncUrlState({
        page: overrides.page ?? page,
        pageSize: overrides.pageSize ?? pageSize,
        includeArchived: overrides.includeArchived ?? includeArchived,
        q: overrides.q ?? query,
        label: overrides.label ?? labelFilter,
        sort: overrides.sort ?? sortBy,
      })
    },
    [page, pageSize, includeArchived, query, labelFilter, sortBy],
  )

  const availableLabelOptions = useMemo(() => {
    const set = new Set<string>()
    for (const item of prompts) {
      for (const key of Object.keys(item.labels)) {
        set.add(key)
      }
    }
    return [
      { value: 'all', label: 'All labels' },
      ...Array.from(set)
        .sort((a, b) => a.localeCompare(b))
        .map((label) => ({ value: label, label })),
    ]
  }, [prompts])

  const filteredPrompts = useMemo(() => {
    const normalizedQuery = query.trim().toLowerCase()
    const matches = prompts.filter((item) => {
      if (labelFilter !== 'all' && !(labelFilter in item.labels)) {
        return false
      }
      if (!normalizedQuery) return true
      return item.name.toLowerCase().includes(normalizedQuery)
    })

    if (sortBy === 'name-asc') {
      return [...matches].sort((a, b) => a.name.localeCompare(b.name))
    }
    if (sortBy === 'name-desc') {
      return [...matches].sort((a, b) => b.name.localeCompare(a.name))
    }
    if (sortBy === 'version-desc') {
      return [...matches].sort((a, b) => b.latest_version - a.latest_version)
    }

    const withTimestamps = matches.map((item) => ({
      item,
      timestamp: Date.parse(item.updated_at),
    }))
    withTimestamps.sort((a, b) =>
      sortBy === 'updated-asc' ? a.timestamp - b.timestamp : b.timestamp - a.timestamp,
    )
    return withTimestamps.map((entry) => entry.item)
  }, [prompts, query, labelFilter, sortBy])

  function handleQueryChange(nextQuery: string) {
    setQuery(nextQuery)
    updateUrl({ q: nextQuery })
  }

  function handleLabelFilterChange(nextLabel: string) {
    setLabelFilter(nextLabel)
    updateUrl({ label: nextLabel })
  }

  function handleSortChange(nextSort: SortOption) {
    setSortBy(nextSort)
    updateUrl({ sort: nextSort })
  }

  function handleIncludeArchivedChange(checked: boolean) {
    setIncludeArchived(checked)
    setPage(1)
    updateUrl({ includeArchived: checked, page: 1 })
  }

  function handlePageSizeChange(nextSize: number) {
    setPageSize(nextSize)
    setPage(1)
    updateUrl({ pageSize: nextSize, page: 1 })
  }

  function handlePageChange(nextPage: number) {
    setPage(nextPage)
    updateUrl({ page: nextPage })
  }

  function clearFilters() {
    setQuery('')
    setLabelFilter('all')
    setSortBy('updated-desc')
    if (includeArchived) {
      setIncludeArchived(false)
      setPage(1)
      updateUrl({ q: '', label: 'all', sort: 'updated-desc', includeArchived: false, page: 1 })
    } else {
      updateUrl({ q: '', label: 'all', sort: 'updated-desc' })
    }
  }

  function handleToggleLabelBadge(label: string) {
    const next = labelFilter === label ? 'all' : label
    setLabelFilter(next)
    updateUrl({ label: next })
  }

  async function handleCopyName(name: string) {
    try {
      await navigator.clipboard.writeText(name)
      setCopiedName(name)
      setStatusMessage(`Copied "${name}" to clipboard.`)
      window.setTimeout(() => {
        setCopiedName((current) => (current === name ? null : current))
        setStatusMessage((current) =>
          current === `Copied "${name}" to clipboard.` ? '' : current,
        )
      }, 2200)
    } catch {
      setStatusMessage('Clipboard access is unavailable.')
    }
  }

  function handlePromptCreated(created: PromptDetail) {
    setStatusMessage(`Created prompt "${created.name}".`)
    setRefreshTick((t) => t + 1)
    navigate(promptPath(projectId, created.name))
  }

  function handlePromptArchived(promptName: string) {
    setStatusMessage(`Archived prompt "${promptName}".`)
    setRefreshTick((t) => t + 1)
  }

  const hasClientFilters = Boolean(query.trim()) || labelFilter !== 'all'
  const hasAnyFilters = hasClientFilters || includeArchived
  const isMultiPage = (pagination?.total_pages ?? 0) > 1
  const projectDisplayName = project?.name ?? 'Project'

  return (
    <div className="shell-page">
      <div className="shell-page__heading projects-page__heading">
        <div>
          <p className="shell-breadcrumb">
            <a href="/projects" onClick={(event) => handleOpenLink(event, '/projects')}>
              Projects
            </a>
            <span>/</span>
            <a
              href={projectPath(projectId, 'overview')}
              onClick={(event) => handleOpenLink(event, projectPath(projectId, 'overview'))}
            >
              {projectDisplayName}
            </a>
            <span>/</span>
            Prompts
          </p>
          <h1>Prompts</h1>
          <p className="shell-page__description">
            Browse, create, and organize prompt templates for {projectDisplayName}.
          </p>
        </div>
        <button
          type="button"
          className="primary-button projects-create-btn"
          onClick={() => setCreateOpen(true)}
        >
          New prompt
        </button>
      </div>

      {statusMessage && (
        <div className="prompts-status-banner" role="status" aria-live="polite">
          <span>{statusMessage}</span>
        </div>
      )}

      {!isLoading && !error && (prompts.length > 0 || hasAnyFilters) && (
        <div className="prompts-toolbar-wrap">
          <div className="projects-toolbar" role="search" aria-label="Filter prompts">
            <div className="projects-search-field">
              <label htmlFor={searchId} className="sr-only">
                Filter prompts on this page by name
              </label>
              {searchIcon}
              <input
                id={searchId}
                type="search"
                value={query}
                onChange={(event) => handleQueryChange(event.target.value)}
                placeholder={isMultiPage ? 'Filter this page by name…' : 'Search prompts by name…'}
                autoComplete="off"
                spellCheck={false}
              />
            </div>

            <div className="projects-toolbar__controls">
              <SelectMenu
                label="Label"
                value={labelFilter}
                options={availableLabelOptions}
                onChange={handleLabelFilterChange}
              />

              <SelectMenu
                label="Sort"
                value={sortBy}
                options={SORT_OPTIONS}
                onChange={(val) => handleSortChange(val as SortOption)}
              />

              <ToggleSwitch
                label="Show archived"
                checked={includeArchived}
                onChange={handleIncludeArchivedChange}
              />
            </div>
          </div>

          {(isMultiPage || isRefetching || hasAnyFilters) && (
            <div className="prompts-toolbar-meta">
              <div className="prompts-toolbar-meta__left">
                {hasAnyFilters && (
                  <span className="tabular-nums">
                    Showing {filteredPrompts.length} of {prompts.length}{' '}
                    {isMultiPage ? 'on this page' : prompts.length === 1 ? 'prompt' : 'prompts'}
                  </span>
                )}
                {isMultiPage && (
                  <span>
                    Search, label filter, and sort apply to the {prompts.length} prompts on this
                    page.
                  </span>
                )}
              </div>
              <div className="prompts-toolbar-meta__right">
                {isRefetching && (
                  <span className="prompts-refetch-status" aria-live="polite">
                    Updating…
                  </span>
                )}
                {hasAnyFilters && (
                  <button
                    type="button"
                    className="prompts-clear-inline"
                    onClick={clearFilters}
                  >
                    Clear filters
                  </button>
                )}
              </div>
            </div>
          )}
        </div>
      )}

      {isLoading ? (
        <div className="projects-skeleton" aria-busy="true" aria-label="Loading prompts">
          <div className="projects-skeleton__row" />
          <div className="projects-skeleton__row" />
          <div className="projects-skeleton__row" />
          <div className="projects-skeleton__row" />
        </div>
      ) : error ? (
        <div className="shell-empty-state" role="alert">
          <h2>Could not load prompts</h2>
          <p>{error}</p>
          <button
            type="button"
            className="secondary-button empty-state-action"
            onClick={() => setRefreshTick((t) => t + 1)}
          >
            Retry
          </button>
        </div>
      ) : prompts.length === 0 && !hasAnyFilters ? (
        <div className="shell-empty-state">
          <span className="shell-empty-state__icon">{emptyPromptsIcon}</span>
          <h2>No prompts yet</h2>
          <p>
            Create your first prompt template to start versioning, labeling, and evaluating runs
            in {projectDisplayName}.
          </p>
          <button
            type="button"
            className="primary-button empty-state-action"
            onClick={() => setCreateOpen(true)}
          >
            New prompt
          </button>
        </div>
      ) : filteredPrompts.length === 0 ? (
        <div className="shell-empty-state">
          <h2>No prompts match your filters</h2>
          <p>Adjust your search, label filter, or archived toggle to view available prompts.</p>
          <button
            type="button"
            className="secondary-button empty-state-action"
            onClick={clearFilters}
          >
            Clear filters
          </button>
        </div>
      ) : isMobile ? (
        <div className="projects-mobile-list">
          {filteredPrompts.map((prompt) => {
            const detailHref = promptPath(projectId, prompt.name)
            return (
              <article key={prompt.name} className="projects-mobile-card">
                <div className="projects-mobile-card__top">
                  <div className="prompts-name-cell">
                    <a
                      href={detailHref}
                      className="projects-name-link prompts-slug-link"
                      translate="no"
                      onClick={(event) => handleOpenLink(event, detailHref)}
                    >
                      {prompt.name}
                    </a>
                    {prompt.archived && <span className="prompt-archived-badge">Archived</span>}
                  </div>
                  <PromptActionMenu
                    projectId={projectId}
                    prompt={prompt}
                    copiedName={copiedName}
                    onCopyName={handleCopyName}
                    onArchive={setArchiveTarget}
                  />
                </div>
                <div className="prompts-mobile-card__labels">
                  <PromptLabelsCell
                    labels={prompt.labels}
                    activeLabel={labelFilter}
                    onSelectLabel={handleToggleLabelBadge}
                  />
                </div>
                <div className="projects-mobile-card__meta">
                  <span className="tabular-nums">v{prompt.latest_version}</span>
                  <span>Updated {formatDateTime(prompt.updated_at)}</span>
                </div>
              </article>
            )
          })}
        </div>
      ) : (
        <div className="projects-table-wrap">
          <table className="projects-table prompts-table">
            <thead>
              <tr>
                <th scope="col">Prompt</th>
                <th scope="col" className="prompts-col-numeric">
                  Latest version
                </th>
                <th scope="col">Labels</th>
                <th scope="col">Updated</th>
                <th scope="col" className="projects-table__actions-col">
                  Actions
                </th>
              </tr>
            </thead>
            <tbody>
              {filteredPrompts.map((prompt) => {
                const detailHref = promptPath(projectId, prompt.name)
                return (
                  <tr
                    key={prompt.name}
                    className="prompts-table__row"
                    onClick={(event) => {
                      const target = event.target as HTMLElement
                      if (target.closest('a, button, input, select, [role="menu"]')) return
                      if (window.getSelection()?.toString()) return
                      if (event.metaKey || event.ctrlKey) {
                        window.open(detailHref, '_blank', 'noopener,noreferrer')
                        return
                      }
                      navigate(detailHref)
                    }}
                  >
                    <td>
                      <div className="prompts-name-cell">
                        <a
                          href={detailHref}
                          className="projects-name-link prompts-slug-link"
                          translate="no"
                          onClick={(event) => handleOpenLink(event, detailHref)}
                        >
                          {prompt.name}
                        </a>
                        <button
                          type="button"
                          className={`prompts-copy-inline-btn${copiedName === prompt.name ? ' is-copied' : ''}`}
                          aria-label={`Copy ${prompt.name}`}
                          title={copiedName === prompt.name ? 'Copied' : 'Copy prompt name'}
                          onClick={(event) => {
                            event.stopPropagation()
                            void handleCopyName(prompt.name)
                          }}
                        >
                          {copiedName === prompt.name ? checkIcon : copyIcon}
                        </button>
                        {prompt.archived && <span className="prompt-archived-badge">Archived</span>}
                      </div>
                    </td>
                    <td className="prompts-col-numeric tabular-nums">
                      v{prompt.latest_version}
                    </td>
                    <td>
                      <PromptLabelsCell
                        labels={prompt.labels}
                        activeLabel={labelFilter}
                        onSelectLabel={handleToggleLabelBadge}
                      />
                    </td>
                    <td className="projects-table__date">
                      {formatDateTime(prompt.updated_at)}
                    </td>
                    <td className="projects-table__actions-col">
                      <PromptActionMenu
                        projectId={projectId}
                        prompt={prompt}
                        copiedName={copiedName}
                        onCopyName={handleCopyName}
                        onArchive={setArchiveTarget}
                      />
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}

      {!isLoading && !error && pagination && pagination.total_items > 0 && (
        <nav className="prompts-pagination" aria-label="Prompts pagination">
          <div className="prompts-pagination__info">
            <span className="tabular-nums">
              Page {pagination.page} of {pagination.total_pages} · {pagination.total_items}{' '}
              {pagination.total_items === 1 ? 'prompt' : 'prompts'}
            </span>
          </div>
          <div className="prompts-pagination__controls">
            <SelectMenu
              label="Per page"
              value={String(pageSize)}
              options={PAGE_SIZE_SELECT_OPTIONS}
              onChange={(val) => handlePageSizeChange(Number(val))}
              placement="top"
              align="right"
              compact
            />
            <button
              type="button"
              className="secondary-button secondary-button--sm"
              disabled={pagination.page <= 1 || isRefetching}
              onClick={() => handlePageChange(pagination.page - 1)}
            >
              Previous
            </button>
            <button
              type="button"
              className="secondary-button secondary-button--sm"
              disabled={pagination.page >= pagination.total_pages || isRefetching}
              onClick={() => handlePageChange(pagination.page + 1)}
            >
              Next
            </button>
          </div>
        </nav>
      )}

      <CreatePromptDialog
        projectId={projectId}
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        onCreated={handlePromptCreated}
      />

      <ArchivePromptDialog
        projectId={projectId}
        prompt={archiveTarget}
        onClose={() => setArchiveTarget(null)}
        onArchived={handlePromptArchived}
        onManageLabels={(prompt) => navigate(`${promptPath(projectId, prompt.name)}?tab=labels`)}
      />
    </div>
  )
}
