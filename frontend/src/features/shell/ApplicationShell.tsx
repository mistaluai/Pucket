import { useCallback, useEffect, useMemo, useState } from 'react'
import type { KeyboardEvent as ReactKeyboardEvent, MouseEvent as ReactMouseEvent, ReactNode } from 'react'
import { useAuth } from '../auth/AuthContext'
import { readSessionToken } from '../auth/sessionStorage'
import { ApiError } from '../../lib/api/client'
import { projectApi } from '../projects/api/projectApi'
import type { Project } from '../projects/api/projectApi'

type IconName = 'grid' | 'prompts' | 'flask' | 'runs' | 'check' | 'users' | 'settings' | 'search' | 'sun' | 'moon' | 'menu' | 'chevron' | 'close' | 'logout'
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

function navigate(path: string, replace = false) {
  window.history[replace ? 'replaceState' : 'pushState']({}, '', path)
  window.dispatchEvent(new PopStateEvent('popstate'))
}

function handleLinkNavigation(event: ReactMouseEvent<HTMLAnchorElement>, href: string, onClose?: () => void) {
  if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
  event.preventDefault()
  navigate(href)
  onClose?.()
}

function projectPath(projectId: string, segment = 'overview') { return `/projects/${projectId}/${segment}` }
function getProjectId(path: string) { return path.match(/^\/projects\/([^/]+)/)?.[1] ?? null }
function getSegment(path: string) { return path.match(/^\/projects\/[^/]+\/([^/]+)/)?.[1] ?? 'overview' }

function useCurrentPath() {
  const [path, setPath] = useState(() => window.location.pathname)
  useEffect(() => { const update = () => setPath(window.location.pathname); window.addEventListener('popstate', update); return () => window.removeEventListener('popstate', update) }, [])
  return path
}

function Icon({ name, size = 16 }: { name: IconName; size?: number }) {
  const common = { width: size, height: size, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 1.8, strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const, 'aria-hidden': true }
  const paths: Record<IconName, ReactNode> = {
    grid: <><rect x="3" y="3" width="7" height="7" rx="1" /><rect x="14" y="3" width="7" height="7" rx="1" /><rect x="3" y="14" width="7" height="7" rx="1" /><rect x="14" y="14" width="7" height="7" rx="1" /></>,
    prompts: <><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v15H6.5A2.5 2.5 0 0 0 4 20.5Z" /><path d="M4 5.5v15M8 7h8M8 11h8" /></>,
    flask: <><path d="M9 3h6M10 3v6l-5.3 9.2A1.2 1.2 0 0 0 5.7 20h12.6a1.2 1.2 0 0 0 1-1.8L14 9V3" /><path d="M7.7 15h8.6" /></>,
    runs: <><path d="M5 4h14v16H5z" /><path d="m9 8 2 2-2 2M13 14h3" /></>,
    check: <><path d="M12 3 5 6v5c0 4.4 3 8.4 7 10 4-1.6 7-5.6 7-10V6z" /><path d="m9 12 2 2 4-4" /></>,
    users: <><path d="M16 20v-1.5a3.5 3.5 0 0 0-3.5-3.5h-5A3.5 3.5 0 0 0 4 18.5V20" /><circle cx="10" cy="8" r="3" /><path d="M16 4.5a3 3 0 0 1 0 5.8M20 20v-1.5a3.5 3.5 0 0 0-2.5-3.3" /></>,
    settings: <><circle cx="12" cy="12" r="3" /><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1-1.5 1.5-.1-.1a1.7 1.7 0 0 0-1.9-.3 1.7 1.7 0 0 0-1 1.5v.2h-2.2v-.2a1.7 1.7 0 0 0-1-1.5 1.7 1.7 0 0 0-1.9.3l-.1.1-1.5-1.5.1-.1a1.7 1.7 0 0 0 .3-1.9 1.7 1.7 0 0 0-1.5-1H5.3v-2.2h.2a1.7 1.7 0 0 0 1.5-1 1.7 1.7 0 0 0-.3-1.9l-.1-.1 1.5-1.5.1.1a1.7 1.7 0 0 0 1.9.3 1.7 1.7 0 0 0 1-1.5v-.2h2.2v.2a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.9-.3l.1-.1 1.5 1.5-.1.1a1.7 1.7 0 0 0-.3 1.9 1.7 1.7 0 0 0 1.5 1h.2V14h-.2a1.7 1.7 0 0 0-1.5 1Z" /></>,
    search: <><circle cx="10.8" cy="10.8" r="6.8" /><path d="m16 16 4.5 4.5" /></>,
    sun: <><circle cx="12" cy="12" r="4" /><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" /></>,
    moon: <path d="M20.5 15.5A8.5 8.5 0 0 1 8.5 3.5 8.5 8.5 0 1 0 20.5 15.5Z" />,
    menu: <><path d="M4 7h16M4 12h16M4 17h16" /></>,
    chevron: <path d="m7 10 5 5 5-5" />,
    close: <><path d="m6 6 12 12M18 6 6 18" /></>,
    logout: <><path d="M10 5H5v14h5M14 8l4 4-4 4M18 12H9" /></>,
  }
  return <svg {...common}>{paths[name]}</svg>
}

function Brand({ compact = false }: { compact?: boolean }) { return <div className="shell-brand" aria-label="Pucket home"><span className="shell-brand__mark" aria-hidden="true"><span /></span>{!compact && <span>Pucket</span>}</div> }

function ThemeToggle() {
  const [dark, setDark] = useState(() => {
    const saved = localStorage.getItem('pucket-theme')
    const next = saved === 'dark' || (saved === null && window.matchMedia('(prefers-color-scheme: dark)').matches)
    document.documentElement.dataset.theme = next ? 'dark' : 'light'
    return next
  })
  const toggle = () => { const next = !dark; document.documentElement.dataset.theme = next ? 'dark' : 'light'; localStorage.setItem('pucket-theme', next ? 'dark' : 'light'); setDark(next) }
  return <button className="shell-icon-button" type="button" aria-label={dark ? 'Use light theme' : 'Use dark theme'} onClick={toggle} title={dark ? 'Use light theme' : 'Use dark theme'}><Icon name={dark ? 'sun' : 'moon'} /></button>
}

function UserMenu({ displayName, email, onLogout }: { displayName: string; email: string; onLogout: () => void }) {
  const [open, setOpen] = useState(false)
  return <div className="shell-user-menu-wrap"><button className="shell-user-menu" type="button" aria-label={`Open account menu for ${displayName}`} aria-expanded={open} onClick={() => setOpen(!open)}><span className="shell-avatar">{displayName.slice(0, 1).toUpperCase()}</span></button>{open && <div className="shell-user-menu__popover" role="menu"><div className="shell-user-menu__identity"><strong>{displayName}</strong><span>{email}</span></div><button type="button" role="menuitem" onClick={onLogout}><Icon name="logout" size={15} />Sign out</button></div>}</div>
}

function ProjectSwitcher({ project, projects, onSelect }: { project: Project | null; projects: Project[]; onSelect: (projectId: string) => void }) {
  const [open, setOpen] = useState(false)
  return <div className="project-switcher"><button className="project-switcher__button" type="button" aria-expanded={open} onClick={() => setOpen(!open)}><span className="project-switcher__avatar">{project?.name.slice(0, 1).toUpperCase() ?? '—'}</span><span className="project-switcher__name">{project?.name ?? 'No project selected'}</span><Icon name="chevron" size={14} /></button>{open && <div className="project-switcher__menu" role="menu">{projects.length === 0 ? <p className="shell-menu-empty">No projects available</p> : projects.map((item) => <button key={item.id} type="button" role="menuitem" className={item.id === project?.id ? 'is-selected' : ''} onClick={() => { onSelect(item.id); setOpen(false) }}>{item.name}<span>{item.role === 'owner' ? 'Owner' : 'Collaborator'}</span></button>)}</div>}</div>
}

function Sidebar({ project, projects, path, collapsed, displayName, email, onClose, onSelectProject, onLogout }: { project: Project | null; projects: Project[]; path: string; collapsed: boolean; displayName: string; email: string; onClose?: () => void; onSelectProject: (id: string) => void; onLogout: () => void }) {
  const currentSegment = getSegment(path)
  return <aside className={`shell-sidebar${collapsed ? ' is-collapsed' : ''}`} aria-label="Primary navigation"><div className="shell-sidebar__top"><a href={project ? projectPath(project.id) : '/'} onClick={(event) => project && handleLinkNavigation(event, projectPath(project.id), onClose)}><Brand compact={collapsed} /></a><button className="shell-mobile-close" type="button" aria-label="Close navigation" onClick={onClose}><Icon name="close" /></button></div>{!collapsed && <ProjectSwitcher project={project} projects={projects} onSelect={onSelectProject} />}<nav className="shell-nav" aria-label="Project sections">{navItems.map((item) => { const active = currentSegment === item.segment; const href = project ? projectPath(project.id, item.segment) : '#'; return <a key={item.segment} className={`shell-nav__item${active ? ' is-active' : ''}`} href={href} aria-current={active ? 'page' : undefined} title={collapsed ? item.label : undefined} onClick={(event) => project && handleLinkNavigation(event, href, onClose)}><Icon name={item.icon} /><span>{item.label}</span></a> })}</nav>{!collapsed && <div className="shell-sidebar__footer"><button className="shell-user-button" type="button" onClick={onLogout}><span className="shell-avatar">{displayName.slice(0, 1).toUpperCase()}</span><span className="shell-user-button__copy"><strong>{displayName}</strong><small>{email}</small></span><Icon name="logout" size={15} /></button></div>}</aside>
}

function CommandPalette({ project, onClose }: { project: Project | null; onClose: () => void }) {
  const [query, setQuery] = useState('')
  const [selectedIndex, setSelectedIndex] = useState(0)
  const [input, setInput] = useState<HTMLInputElement | null>(null)
  const options = useMemo(() => navItems.map((item) => ({ ...item, href: project ? projectPath(project.id, item.segment) : '#' })).filter((item) => item.label.toLowerCase().includes(query.toLowerCase())), [project, query])
  useEffect(() => { const onKey = (event: KeyboardEvent) => { if (event.key === 'Escape') onClose() }; window.addEventListener('keydown', onKey); return () => window.removeEventListener('keydown', onKey) }, [onClose])
  useEffect(() => { if (window.matchMedia('(min-width: 768px)').matches) input?.focus() }, [input])
  useEffect(() => setSelectedIndex(0), [query])
  const onInputKeyDown = (event: ReactKeyboardEvent<HTMLInputElement>) => { if (!options.length) return; if (event.key === 'ArrowDown') { event.preventDefault(); setSelectedIndex((index) => (index + 1) % options.length) }; if (event.key === 'ArrowUp') { event.preventDefault(); setSelectedIndex((index) => (index - 1 + options.length) % options.length) }; if (event.key === 'Enter') { event.preventDefault(); navigate(options[selectedIndex].href); onClose() } }
  return <div className="command-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose() }}><section className="command-palette" role="dialog" aria-modal="true" aria-label="Command palette"><div className="command-input-wrap"><Icon name="search" /><input ref={setInput} value={query} onChange={(event) => setQuery(event.target.value)} onKeyDown={onInputKeyDown} placeholder="Jump to a section…" aria-label="Search navigation" name="command-search" autoComplete="off" /></div><div className="command-results" role="listbox">{options.length ? options.map((item, index) => <a key={item.segment} className={index === selectedIndex ? 'is-selected' : ''} href={item.href} role="option" aria-selected={index === selectedIndex} onMouseEnter={() => setSelectedIndex(index)} onClick={(event) => handleLinkNavigation(event, item.href, onClose)}><Icon name={item.icon} /><span>{item.label}</span><kbd>↵</kbd></a>) : <p className="shell-menu-empty">No sections found</p>}</div><div className="command-footer"><span>Navigate sections</span><kbd>↑↓</kbd><span>Choose</span><kbd>Esc</kbd><span>Close</span></div></section></div>
}

function PlaceholderPage({ segment, project }: { segment: string; project: Project | null }) {
  const item = navItems.find((nav) => nav.segment === segment) ?? navItems[0]
  return <div className="shell-page"><div className="shell-page__heading"><div><p className="shell-breadcrumb">{project?.name ?? 'Project'} <span>/</span> {item.label}</p><h1>{item.label}</h1><p className="shell-page__description">This workspace area is ready for the {item.label.toLowerCase()} workflow.</p></div></div><div className="shell-empty-state"><span className="shell-empty-state__icon"><Icon name={item.icon} size={20} /></span><h2>{item.label} is coming together</h2><p>The shared application shell is in place. Feature work for this area will appear here next.</p></div></div>
}

function NotFoundPage() {
  return <div className="shell-empty-state shell-empty-state--page"><h1>Page not found</h1><p>That Pucket page does not exist. Use the navigation to return to a project area.</p></div>
}

export function ApplicationShell({ children }: { children?: ReactNode }) {
  const path = useCurrentPath()
  const { user, logout } = useAuth()
  const [projects, setProjects] = useState<Project[]>([])
  const [projectError, setProjectError] = useState<string | null>(null)
  const [sidebarCollapsed, setSidebarCollapsed] = useState(() => localStorage.getItem('pucket-sidebar') === 'collapsed')
  const [mobileOpen, setMobileOpen] = useState(false)
  const [paletteOpen, setPaletteOpen] = useState(false)
  const projectId = getProjectId(path)
  const project = projects.find((item) => item.id === projectId) ?? projects[0] ?? null
  useEffect(() => { const token = readSessionToken(); if (!token) return; const controller = new AbortController(); projectApi.list(token, controller.signal).then((response) => setProjects(response.items), (error: unknown) => { if (error instanceof DOMException && error.name === 'AbortError') return; setProjectError(error instanceof ApiError ? error.message : 'Projects could not be loaded.') }); return () => controller.abort() }, [])
  useEffect(() => { if (path === '/' && projects[0]) navigate(projectPath(projects[0].id), true); else if (projectId && projects.length && !projects.some((item) => item.id === projectId)) navigate(projectPath(projects[0].id), true) }, [path, projectId, projects])
  useEffect(() => { const onKey = (event: KeyboardEvent) => { if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') { event.preventDefault(); setPaletteOpen(true) } }; window.addEventListener('keydown', onKey); return () => window.removeEventListener('keydown', onKey) }, [])
  const toggleSidebar = useCallback(() => { setSidebarCollapsed((value) => { const next = !value; localStorage.setItem('pucket-sidebar', next ? 'collapsed' : 'expanded'); return next }) }, [])
  const selectProject = (id: string) => navigate(projectPath(id))
  const displayName = user?.full_name || user?.email?.split('@')[0] || 'Account'
  const segment = getSegment(path)
  const knownRoute = navItems.some((item) => item.segment === segment)
  const validProjectPath = path === '/' || /^\/projects\/[^/]+(?:\/[^/]+)?$/.test(path)
  return <div className={`application-shell${sidebarCollapsed ? ' sidebar-collapsed' : ''}`}><a className="skip-link" href="#main-content">Skip to content</a><div className={`shell-sidebar-layer${mobileOpen ? ' is-open' : ''}`}><Sidebar project={project} projects={projects} path={path} collapsed={sidebarCollapsed} displayName={displayName} email={user?.email ?? ''} onClose={() => setMobileOpen(false)} onSelectProject={selectProject} onLogout={logout} /></div><main id="main-content" className="shell-main" tabIndex={-1}><header className="shell-header"><div className="shell-header__left"><button className="shell-mobile-menu shell-icon-button" type="button" aria-label="Open navigation" onClick={() => setMobileOpen(true)}><Icon name="menu" /></button><button className="shell-collapse-button shell-icon-button" type="button" aria-label={sidebarCollapsed ? 'Expand navigation' : 'Collapse navigation'} onClick={toggleSidebar}><Icon name="menu" /></button><div className="shell-header__context">{project?.name ?? 'Pucket'}<span>/</span>{navItems.find((item) => item.segment === segment)?.label ?? 'Overview'}</div></div><div className="shell-header__actions"><button className="shell-search-trigger" type="button" onClick={() => setPaletteOpen(true)}><Icon name="search" /><span>Search sections…</span><kbd>⌘ K</kbd></button><ThemeToggle /><UserMenu displayName={displayName} email={user?.email ?? ''} onLogout={logout} /></div></header><div className="shell-content">{projectError ? <div className="shell-error" role="alert">{projectError}</div> : projects.length === 0 ? <div className="shell-empty-state shell-empty-state--page"><h1>No projects yet</h1><p>Create a project to start managing prompts, experiments, and runs.</p></div> : !validProjectPath || !knownRoute ? <NotFoundPage /> : children ?? <PlaceholderPage segment={segment} project={project} />}</div></main>{mobileOpen && <button className="shell-drawer-backdrop" type="button" aria-label="Close navigation" onClick={() => setMobileOpen(false)} />}{paletteOpen && <CommandPalette project={project} onClose={() => setPaletteOpen(false)} />}</div>
}
