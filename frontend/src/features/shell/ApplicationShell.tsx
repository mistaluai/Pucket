import { Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { KeyboardEvent as ReactKeyboardEvent, MouseEvent as ReactMouseEvent, ReactNode } from 'react'
import { useAuth } from '../auth/AuthContext'
import { ProjectsProvider, useProjects } from '../projects/ProjectsContext'
import type { Project } from '../projects/api/projectApi'
import { formatRoleLabel, navigate, projectPath } from '../projects/utils'

const CreateProjectDialog = lazy(() =>
  import('../projects/components/CreateProjectDialog').then((m) => ({
    default: m.CreateProjectDialog,
  })),
)
const ProjectOverviewPage = lazy(() =>
  import('../projects/components/ProjectOverviewPage').then((m) => ({
    default: m.ProjectOverviewPage,
  })),
)
const ProjectSettingsPage = lazy(() =>
  import('../projects/components/ProjectSettingsPage').then((m) => ({
    default: m.ProjectSettingsPage,
  })),
)
const ProjectsPage = lazy(() =>
  import('../projects/components/ProjectsPage').then((m) => ({
    default: m.ProjectsPage,
  })),
)
const ProjectTeamPage = lazy(() =>
  import('../projects/components/ProjectTeamPage').then((m) => ({
    default: m.ProjectTeamPage,
  })),
)
const PromptsPage = lazy(() =>
  import('../prompts/components/PromptsPage').then((m) => ({
    default: m.PromptsPage,
  })),
)
const PromptDetailPage = lazy(() =>
  import('../prompts/components/PromptDetailPage').then((m) => ({
    default: m.PromptDetailPage,
  })),
)
const EvaluationsPage = lazy(() =>
  import('../evaluations/components/EvaluationsPage').then((m) => ({
    default: m.EvaluationsPage,
  })),
)
const EvaluationDetailPage = lazy(() =>
  import('../evaluations/components/EvaluationDetailPage').then((m) => ({
    default: m.EvaluationDetailPage,
  })),
)

type IconName =
  | 'grid'
  | 'prompts'
  | 'flask'
  | 'runs'
  | 'check'
  | 'users'
  | 'settings'
  | 'search'
  | 'sun'
  | 'moon'
  | 'menu'
  | 'chevron'
  | 'close'
  | 'logout'
  | 'folder'
  | 'plus'

type NavItem = { label: string; segment: string; icon: IconName }

const navItems: NavItem[] = [
  { label: 'Overview', segment: 'overview', icon: 'grid' },
  { label: 'Prompts', segment: 'prompts', icon: 'prompts' },
  { label: 'Experiments', segment: 'experiments', icon: 'flask' },
  { label: 'Runs', segment: 'runs', icon: 'runs' },
  { label: 'Evaluations', segment: 'evaluations', icon: 'check' },
  { label: 'Team', segment: 'team', icon: 'users' },
  { label: 'Project settings', segment: 'settings', icon: 'settings' },
]

function handleLinkNavigation(
  event: ReactMouseEvent<HTMLAnchorElement>,
  href: string,
  onClose?: () => void,
) {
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
  onClose?.()
}

function getProjectId(path: string): string | null {
  return path.match(/^\/projects\/([^/]+)/)?.[1] ?? null
}

function getSegment(path: string): string {
  return path.match(/^\/projects\/[^/]+\/([^/]+)/)?.[1] ?? 'overview'
}

function getPromptName(path: string): string | null {
  const match = path.match(/^\/projects\/[^/]+\/prompts\/([^/]+)$/)
  return match ? decodeURIComponent(match[1]) : null
}

function getEvaluationSchemaId(path: string): string | null {
  const match = path.match(/^\/projects\/[^/]+\/evaluations\/([^/]+)$/)
  return match ? decodeURIComponent(match[1]) : null
}

function useCurrentPath() {
  const [path, setPath] = useState(() => window.location.pathname)
  useEffect(() => {
    const update = () => setPath(window.location.pathname)
    window.addEventListener('popstate', update)
    return () => window.removeEventListener('popstate', update)
  }, [])
  return path
}

function Icon({ name, size = 16 }: { name: IconName; size?: number }) {
  const common = {
    width: size,
    height: size,
    viewBox: '0 0 24 24',
    fill: 'none',
    stroke: 'currentColor',
    strokeWidth: 1.8,
    strokeLinecap: 'round' as const,
    strokeLinejoin: 'round' as const,
    'aria-hidden': true,
  }
  const paths: Record<IconName, ReactNode> = {
    grid: (
      <>
        <rect x="3" y="3" width="7" height="7" rx="1" />
        <rect x="14" y="3" width="7" height="7" rx="1" />
        <rect x="3" y="14" width="7" height="7" rx="1" />
        <rect x="14" y="14" width="7" height="7" rx="1" />
      </>
    ),
    prompts: (
      <>
        <path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v15H6.5A2.5 2.5 0 0 0 4 20.5Z" />
        <path d="M4 5.5v15M8 7h8M8 11h8" />
      </>
    ),
    flask: (
      <>
        <path d="M9 3h6M10 3v6l-5.3 9.2A1.2 1.2 0 0 0 5.7 20h12.6a1.2 1.2 0 0 0 1-1.8L14 9V3" />
        <path d="M7.7 15h8.6" />
      </>
    ),
    runs: (
      <>
        <path d="M5 4h14v16H5z" />
        <path d="m9 8 2 2-2 2M13 14h3" />
      </>
    ),
    check: (
      <>
        <path d="M12 3 5 6v5c0 4.4 3 8.4 7 10 4-1.6 7-5.6 7-10V6z" />
        <path d="m9 12 2 2 4-4" />
      </>
    ),
    users: (
      <>
        <path d="M16 20v-1.5a3.5 3.5 0 0 0-3.5-3.5h-5A3.5 3.5 0 0 0 4 18.5V20" />
        <circle cx="10" cy="8" r="3" />
        <path d="M16 4.5a3 3 0 0 1 0 5.8M20 20v-1.5a3.5 3.5 0 0 0-2.5-3.3" />
      </>
    ),
    settings: (
      <>
        <circle cx="12" cy="12" r="3" />
        <path d="M19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1-1.5 1.5-.1-.1a1.7 1.7 0 0 0-1.9-.3 1.7 1.7 0 0 0-1 1.5v.2h-2.2v-.2a1.7 1.7 0 0 0-1-1.5 1.7 1.7 0 0 0-1.9.3l-.1.1-1.5-1.5.1-.1a1.7 1.7 0 0 0 .3-1.9 1.7 1.7 0 0 0-1.5-1H5.3v-2.2h.2a1.7 1.7 0 0 0 1.5-1 1.7 1.7 0 0 0-.3-1.9l-.1-.1 1.5-1.5.1.1a1.7 1.7 0 0 0 1.9.3 1.7 1.7 0 0 0 1-1.5v-.2h2.2v.2a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.9-.3l.1-.1 1.5 1.5-.1.1a1.7 1.7 0 0 0-.3 1.9 1.7 1.7 0 0 0 1.5 1h.2V14h-.2a1.7 1.7 0 0 0-1.5 1Z" />
      </>
    ),
    search: (
      <>
        <circle cx="10.8" cy="10.8" r="6.8" />
        <path d="m16 16 4.5 4.5" />
      </>
    ),
    sun: (
      <>
        <circle cx="12" cy="12" r="4" />
        <path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
      </>
    ),
    moon: <path d="M20.5 15.5A8.5 8.5 0 0 1 8.5 3.5 8.5 8.5 0 1 0 20.5 15.5Z" />,
    menu: <path d="M4 7h16M4 12h16M4 17h16" />,
    chevron: <path d="m7 10 5 5 5-5" />,
    close: <path d="m6 6 12 12M18 6 6 18" />,
    logout: <path d="M10 5H5v14h5M14 8l4 4-4 4M18 12H9" />,
    folder: (
      <path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z" />
    ),
    plus: <path d="M12 5v14M5 12h14" />,
  }
  return <svg {...common}>{paths[name]}</svg>
}

function Brand({ compact = false }: { compact?: boolean }) {
  return (
    <div className="shell-brand" aria-label="Pucket home">
      <span className="shell-brand__mark" aria-hidden="true">
        <span />
      </span>
      {!compact && <span translate="no">Pucket</span>}
    </div>
  )
}

function applyTheme(isDark: boolean) {
  document.documentElement.dataset.theme = isDark ? 'dark' : 'light'
  const meta = document.querySelector('meta[name="theme-color"]')
  if (meta) meta.setAttribute('content', isDark ? '#09090b' : '#fafafa')
}

function ThemeToggle() {
  const [dark, setDark] = useState(() => {
    const saved = localStorage.getItem('pucket-theme')
    const next =
      saved === 'dark' ||
      (saved === null && window.matchMedia('(prefers-color-scheme: dark)').matches)
    applyTheme(next)
    return next
  })
  const toggle = () => {
    const next = !dark
    applyTheme(next)
    localStorage.setItem('pucket-theme', next ? 'dark' : 'light')
    setDark(next)
  }
  return (
    <button
      className="shell-icon-button"
      type="button"
      aria-label={dark ? 'Use light theme' : 'Use dark theme'}
      onClick={toggle}
      title={dark ? 'Use light theme' : 'Use dark theme'}
    >
      <Icon name={dark ? 'sun' : 'moon'} />
    </button>
  )
}

function UserMenu({
  displayName,
  email,
  onLogout,
}: {
  displayName: string
  email: string
  onLogout: () => void
}) {
  const [open, setOpen] = useState(false)
  const wrapRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) return
    const onPointerDown = (event: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(event.target as Node)) {
        setOpen(false)
      }
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false)
    }
    window.addEventListener('mousedown', onPointerDown)
    window.addEventListener('keydown', onKeyDown)
    return () => {
      window.removeEventListener('mousedown', onPointerDown)
      window.removeEventListener('keydown', onKeyDown)
    }
  }, [open])

  return (
    <div className="shell-user-menu-wrap" ref={wrapRef}>
      <button
        className="shell-user-menu"
        type="button"
        aria-label={`Open account menu for ${displayName}`}
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        <span className="shell-avatar">{displayName.slice(0, 1).toUpperCase()}</span>
      </button>
      {open && (
        <div className="shell-user-menu__popover" role="menu">
          <div className="shell-user-menu__identity">
            <strong>{displayName}</strong>
            <span>{email}</span>
          </div>
          <button type="button" role="menuitem" onClick={onLogout}>
            <Icon name="logout" size={15} />
            Sign out
          </button>
        </div>
      )}
    </div>
  )
}

function ProjectSwitcher({
  project,
  projects,
  onSelect,
  onAllProjects,
  onCreateProject,
}: {
  project: Project | null
  projects: Project[]
  onSelect: (projectId: string) => void
  onAllProjects: () => void
  onCreateProject: () => void
}) {
  const [open, setOpen] = useState(false)
  const wrapRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) return
    const onPointerDown = (event: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(event.target as Node)) {
        setOpen(false)
      }
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false)
    }
    window.addEventListener('mousedown', onPointerDown)
    window.addEventListener('keydown', onKeyDown)
    return () => {
      window.removeEventListener('mousedown', onPointerDown)
      window.removeEventListener('keydown', onKeyDown)
    }
  }, [open])

  return (
    <div className="project-switcher" ref={wrapRef}>
      <button
        className="project-switcher__button"
        type="button"
        aria-label="Switch project"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        <span className="project-switcher__avatar">
          {project?.name.slice(0, 1).toUpperCase() ?? '—'}
        </span>
        <span className="project-switcher__name">{project?.name ?? 'All projects'}</span>
        <Icon name="chevron" size={14} />
      </button>
      {open && (
        <div className="project-switcher__menu" role="menu">
          {projects.length === 0 ? (
            <p className="shell-menu-empty">No projects available</p>
          ) : (
            <div className="project-switcher__list">
              {projects.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  role="menuitem"
                  className={item.id === project?.id ? 'is-selected' : ''}
                  onClick={() => {
                    onSelect(item.id)
                    setOpen(false)
                  }}
                >
                  <span className="project-switcher__item-name">{item.name}</span>
                  <span className="project-switcher__item-role">{formatRoleLabel(item.role)}</span>
                </button>
              ))}
            </div>
          )}
          <div className="project-switcher__divider" />
          <a
            href="/projects"
            role="menuitem"
            className="project-switcher__footer-action"
            onClick={(event) => {
              handleLinkNavigation(event, '/projects', () => setOpen(false))
              onAllProjects()
            }}
          >
            <Icon name="folder" size={14} />
            All projects
          </a>
          <button
            type="button"
            role="menuitem"
            className="project-switcher__footer-action"
            onClick={() => {
              setOpen(false)
              onCreateProject()
            }}
          >
            <Icon name="plus" size={14} />
            Create project
          </button>
        </div>
      )}
    </div>
  )
}

function Sidebar({
  project,
  projects,
  path,
  collapsed,
  displayName,
  email,
  onClose,
  onSelectProject,
  onCreateProject,
  onLogout,
}: {
  project: Project | null
  projects: Project[]
  path: string
  collapsed: boolean
  displayName: string
  email: string
  onClose?: () => void
  onSelectProject: (id: string) => void
  onCreateProject: () => void
  onLogout: () => void
}) {
  const isProjectsIndex = path === '/projects'
  const currentSegment = isProjectsIndex ? '' : getSegment(path)

  return (
    <aside className={`shell-sidebar${collapsed ? ' is-collapsed' : ''}`} aria-label="Primary navigation">
      <div className="shell-sidebar__top">
        <a
          href="/projects"
          onClick={(event) => handleLinkNavigation(event, '/projects', onClose)}
        >
          <Brand compact={collapsed} />
        </a>
        <button
          className="shell-mobile-close"
          type="button"
          aria-label="Close navigation"
          onClick={onClose}
        >
          <Icon name="close" />
        </button>
      </div>

      {!collapsed && (
        <ProjectSwitcher
          project={project}
          projects={projects}
          onSelect={(id) => {
            onSelectProject(id)
            onClose?.()
          }}
          onAllProjects={() => onClose?.()}
          onCreateProject={() => {
            onClose?.()
            onCreateProject()
          }}
        />
      )}

      <nav className="shell-nav" aria-label="Workspace sections">
        <a
          className={`shell-nav__item${isProjectsIndex ? ' is-active' : ''}`}
          href="/projects"
          aria-current={isProjectsIndex ? 'page' : undefined}
          title={collapsed ? 'Projects' : undefined}
          onClick={(event) => handleLinkNavigation(event, '/projects', onClose)}
        >
          <Icon name="folder" />
          <span>Projects</span>
        </a>

        {project && (
          <>
            <div className="shell-nav__divider" aria-hidden="true" />
            {navItems.map((item) => {
              const active = !isProjectsIndex && currentSegment === item.segment
              const href = projectPath(project.id, item.segment)
              return (
                <a
                  key={item.segment}
                  className={`shell-nav__item${active ? ' is-active' : ''}`}
                  href={href}
                  aria-current={active ? 'page' : undefined}
                  title={collapsed ? item.label : undefined}
                  onClick={(event) => handleLinkNavigation(event, href, onClose)}
                >
                  <Icon name={item.icon} />
                  <span>{item.label}</span>
                </a>
              )
            })}
          </>
        )}
      </nav>

      {!collapsed && (
        <div className="shell-sidebar__footer">
          <button className="shell-user-button" type="button" onClick={onLogout}>
            <span className="shell-avatar">{displayName.slice(0, 1).toUpperCase()}</span>
            <span className="shell-user-button__copy">
              <strong>{displayName}</strong>
              <small>{email}</small>
            </span>
            <Icon name="logout" size={15} />
          </button>
        </div>
      )}
    </aside>
  )
}

function CommandPalette({
  project,
  onClose,
}: {
  project: Project | null
  onClose: () => void
}) {
  const [query, setQuery] = useState('')
  const [selectedIndex, setSelectedIndex] = useState(0)
  const [input, setInput] = useState<HTMLInputElement | null>(null)

  const options = useMemo(() => {
    const base = [{ label: 'Projects', segment: 'projects-index', icon: 'folder' as IconName, href: '/projects' }]
    const projectLinks = project
      ? navItems.map((item) => ({
          ...item,
          href: projectPath(project.id, item.segment),
        }))
      : []
    return [...base, ...projectLinks].filter((item) =>
      item.label.toLowerCase().includes(query.toLowerCase()),
    )
  }, [project, query])

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  useEffect(() => {
    if (window.matchMedia('(min-width: 768px)').matches) input?.focus()
  }, [input])

  useEffect(() => setSelectedIndex(0), [query])

  const onInputKeyDown = (event: ReactKeyboardEvent<HTMLInputElement>) => {
    if (!options.length) return
    if (event.key === 'ArrowDown') {
      event.preventDefault()
      setSelectedIndex((index) => (index + 1) % options.length)
    }
    if (event.key === 'ArrowUp') {
      event.preventDefault()
      setSelectedIndex((index) => (index - 1 + options.length) % options.length)
    }
    if (event.key === 'Enter') {
      event.preventDefault()
      navigate(options[selectedIndex].href)
      onClose()
    }
  }

  return (
    <div
      className="command-backdrop"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose()
      }}
    >
      <section className="command-palette" role="dialog" aria-modal="true" aria-label="Command palette">
        <div className="command-input-wrap">
          <Icon name="search" />
          <input
            ref={setInput}
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            onKeyDown={onInputKeyDown}
            placeholder="Jump to a section…"
            aria-label="Search navigation"
            name="command-search"
            autoComplete="off"
          />
        </div>
        <div className="command-results" role="listbox">
          {options.length ? (
            options.map((item, index) => (
              <a
                key={item.segment}
                className={index === selectedIndex ? 'is-selected' : ''}
                href={item.href}
                role="option"
                aria-selected={index === selectedIndex}
                onMouseEnter={() => setSelectedIndex(index)}
                onClick={(event) => handleLinkNavigation(event, item.href, onClose)}
              >
                <Icon name={item.icon} />
                <span>{item.label}</span>
                <kbd>↵</kbd>
              </a>
            ))
          ) : (
            <p className="shell-menu-empty">No sections found</p>
          )}
        </div>
        <div className="command-footer">
          <span>Navigate sections</span>
          <kbd>↑↓</kbd>
          <span>Choose</span>
          <kbd>Esc</kbd>
          <span>Close</span>
        </div>
      </section>
    </div>
  )
}

function PlaceholderPage({ segment, project }: { segment: string; project: Project | null }) {
  const item = navItems.find((nav) => nav.segment === segment) ?? navItems[0]
  return (
    <div className="shell-page">
      <div className="shell-page__heading">
        <div>
          <p className="shell-breadcrumb">
            <a href="/projects" onClick={(event) => handleLinkNavigation(event, '/projects')}>
              Projects
            </a>
            <span>/</span>
            {project?.name ?? 'Project'}
            <span>/</span>
            {item.label}
          </p>
          <h1>{item.label}</h1>
          <p className="shell-page__description">
            This workspace area is ready for the {item.label.toLowerCase()} workflow.
          </p>
        </div>
      </div>
      <div className="shell-empty-state">
        <span className="shell-empty-state__icon">
          <Icon name={item.icon} size={20} />
        </span>
        <h2>{item.label} is coming together</h2>
        <p>The shared application shell is in place. Feature work for this area will appear here next.</p>
      </div>
    </div>
  )
}

function NotFoundPage() {
  return (
    <div className="shell-empty-state shell-empty-state--page">
      <h1>Page not found</h1>
      <p>That Pucket page does not exist. Return to your projects to continue.</p>
      <a
        href="/projects"
        className="secondary-button empty-state-action"
        onClick={(event) => handleLinkNavigation(event, '/projects')}
      >
        Back to projects
      </a>
    </div>
  )
}

function RouteLoadingFallback() {
  return (
    <div className="shell-page" aria-busy="true" aria-label="Loading view">
      <div className="projects-skeleton">
        <div className="projects-skeleton__row" />
        <div className="projects-skeleton__row" />
      </div>
    </div>
  )
}

function ShellContent({
  path,
  projectId,
  children,
}: {
  path: string
  projectId: string | null
  children?: ReactNode
}) {
  const { user, logout } = useAuth()
  const { projects, isLoading, activeProject } = useProjects()
  const [sidebarCollapsed, setSidebarCollapsed] = useState(
    () => localStorage.getItem('pucket-sidebar') === 'collapsed',
  )
  const [mobileOpen, setMobileOpen] = useState(false)
  const [paletteOpen, setPaletteOpen] = useState(false)
  const [createOpen, setCreateOpen] = useState(false)

  useEffect(() => {
    if (isLoading) return
    if (path === '/') {
      if (projects[0]) {
        navigate(projectPath(projects[0].id, 'overview'), true)
      } else {
        navigate('/projects', true)
      }
    }
  }, [path, isLoading, projects])

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        setPaletteOpen(true)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  const toggleSidebar = useCallback(() => {
    setSidebarCollapsed((value) => {
      const next = !value
      localStorage.setItem('pucket-sidebar', next ? 'collapsed' : 'expanded')
      return next
    })
  }, [])

  const selectProject = useCallback((id: string) => {
    navigate(projectPath(id, 'overview'))
  }, [])

  const displayName = user?.full_name || user?.email?.split('@')[0] || 'Account'
  const isProjectsIndex = path === '/projects'
  const segment = getSegment(path)
  const promptName = getPromptName(path)
  const evaluationSchemaId = getEvaluationSchemaId(path)
  const knownRoute = navItems.some((item) => item.segment === segment)

  useEffect(() => {
    if (isProjectsIndex || path === '/') {
      document.title = 'Projects — Pucket'
      return
    }
    const sectionLabel = navItems.find((item) => item.segment === segment)?.label
    if (segment === 'prompts' && promptName) {
      document.title = activeProject
        ? `${promptName} — ${activeProject.name} — Pucket`
        : `${promptName} — Pucket`
      return
    }
    if (activeProject && sectionLabel) {
      document.title = `${sectionLabel} — ${activeProject.name} — Pucket`
      return
    }
    document.title = sectionLabel ? `${sectionLabel} — Pucket` : 'Pucket'
  }, [isProjectsIndex, path, segment, promptName, activeProject])
  const validProjectPath =
    path === '/' ||
    isProjectsIndex ||
    /^\/projects\/[^/]+(?:\/[^/]+)?$/.test(path) ||
    /^\/projects\/[^/]+\/prompts\/[^/]+$/.test(path) ||
    /^\/projects\/[^/]+\/evaluations\/[^/]+$/.test(path)

  const headerContext = isProjectsIndex ? (
    'Projects'
  ) : activeProject ? (
    <>
      {activeProject.name}
      <span>/</span>
      {navItems.find((item) => item.segment === segment)?.label ?? 'Overview'}
    </>
  ) : (
    'Pucket'
  )

  function renderMainContent() {
    if (children) return children
    if (isProjectsIndex || path === '/') {
      return <ProjectsPage onOpenCreate={() => setCreateOpen(true)} />
    }
    if (!validProjectPath || !knownRoute || !projectId) {
      return <NotFoundPage />
    }
    if (segment === 'overview') {
      return <ProjectOverviewPage projectId={projectId} fallbackProject={activeProject} />
    }
    if (segment === 'settings') {
      return <ProjectSettingsPage projectId={projectId} fallbackProject={activeProject} />
    }
    if (segment === 'team') {
      return <ProjectTeamPage projectId={projectId} fallbackProject={activeProject} />
    }
    if (segment === 'prompts') {
      if (promptName) {
        return (
          <PromptDetailPage
            projectId={projectId}
            promptName={promptName}
            project={activeProject}
          />
        )
      }
      return <PromptsPage projectId={projectId} project={activeProject} />
    }
    if (segment === 'evaluations') {
      if (evaluationSchemaId) {
        return (
          <EvaluationDetailPage
            projectId={projectId}
            schemaId={evaluationSchemaId}
            project={activeProject}
          />
        )
      }
      return <EvaluationsPage projectId={projectId} project={activeProject} />
    }
    if (!isLoading && !activeProject) {
      return <ProjectOverviewPage projectId={projectId} fallbackProject={null} />
    }
    return <PlaceholderPage segment={segment} project={activeProject} />
  }

  return (
    <div className={`application-shell${sidebarCollapsed ? ' sidebar-collapsed' : ''}`}>
      <a className="skip-link" href="#main-content">
        Skip to content
      </a>

      <div className={`shell-sidebar-layer${mobileOpen ? ' is-open' : ''}`}>
        <Sidebar
          project={activeProject}
          projects={projects}
          path={path}
          collapsed={sidebarCollapsed}
          displayName={displayName}
          email={user?.email ?? ''}
          onClose={() => setMobileOpen(false)}
          onSelectProject={selectProject}
          onCreateProject={() => setCreateOpen(true)}
          onLogout={logout}
        />
      </div>

      <main id="main-content" className="shell-main" tabIndex={-1}>
        <header className="shell-header">
          <div className="shell-header__left">
            <button
              className="shell-mobile-menu shell-icon-button"
              type="button"
              aria-label="Open navigation"
              onClick={() => setMobileOpen(true)}
            >
              <Icon name="menu" />
            </button>
            <button
              className="shell-collapse-button shell-icon-button"
              type="button"
              aria-label={sidebarCollapsed ? 'Expand navigation' : 'Collapse navigation'}
              onClick={toggleSidebar}
            >
              <Icon name="menu" />
            </button>
            <div className="shell-header__context">{headerContext}</div>
          </div>
          <div className="shell-header__actions">
            <button
              className="shell-search-trigger"
              type="button"
              onClick={() => setPaletteOpen(true)}
            >
              <Icon name="search" />
              <span>Jump to section…</span>
              <kbd>⌘ K</kbd>
            </button>
            <ThemeToggle />
            <UserMenu displayName={displayName} email={user?.email ?? ''} onLogout={logout} />
          </div>
        </header>

        <div className="shell-content">
          <Suspense fallback={<RouteLoadingFallback />}>{renderMainContent()}</Suspense>
        </div>
      </main>

      {mobileOpen && (
        <button
          className="shell-drawer-backdrop"
          type="button"
          aria-label="Close navigation"
          onClick={() => setMobileOpen(false)}
        />
      )}

      {paletteOpen && <CommandPalette project={activeProject} onClose={() => setPaletteOpen(false)} />}

      {createOpen && (
        <Suspense fallback={null}>
          <CreateProjectDialog open={createOpen} onClose={() => setCreateOpen(false)} />
        </Suspense>
      )}
    </div>
  )
}

export function ApplicationShell({
  path: controlledPath,
  children,
}: {
  path?: string
  children?: ReactNode
}) {
  const internalPath = useCurrentPath()
  const path = controlledPath ?? internalPath
  const projectId = getProjectId(path)

  return (
    <ProjectsProvider activeProjectId={projectId}>
      <ShellContent path={path} projectId={projectId}>
        {children}
      </ShellContent>
    </ProjectsProvider>
  )
}
