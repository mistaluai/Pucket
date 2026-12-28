import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../../../App'
import { writeSessionToken } from '../../auth/sessionStorage'
import type { Project, ProjectMember } from '../api/projectApi'

const mockUser = {
  id: 'user-1',
  email: 'owner@pucket.dev',
  full_name: 'Alex Rivera',
  is_active: true,
  created_at: '2026-01-01T00:00:00Z',
}

const projectAlpha: Project = {
  id: '11111111-1111-1111-1111-111111111111',
  name: 'Support Assistant',
  description: 'Customer triage prompts and guardrails',
  owner_id: 'user-1',
  role: 'owner',
  created_at: '2026-02-01T10:00:00Z',
  updated_at: '2026-02-10T12:00:00Z',
}

const projectBeta: Project = {
  id: '22222222-2222-2222-2222-222222222222',
  name: 'Billing Summarizer',
  description: 'Invoice extraction rubric',
  owner_id: 'user-2',
  role: 'collaborator',
  created_at: '2026-02-03T10:00:00Z',
  updated_at: '2026-02-05T12:00:00Z',
}

const alphaMembers: ProjectMember[] = [
  {
    user_id: 'user-1',
    email: 'owner@pucket.dev',
    full_name: 'Alex Rivera',
    role: 'owner',
    joined_at: '2026-02-01T10:00:00Z',
  },
  {
    user_id: 'user-2',
    email: 'collab@pucket.dev',
    full_name: 'Sam Lee',
    role: 'collaborator',
    joined_at: '2026-02-02T10:00:00Z',
  },
]

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function setupFetchMock(
  handler: (url: string, init?: RequestInit) => Promise<Response> | Response,
) {
  const fetchSpy = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const rawUrl = typeof input === 'string' ? input : input.toString()
    const path = rawUrl.replace(/^https?:\/\/[^/]+/, '')
    if (path === '/auth/me') {
      return jsonResponse(mockUser)
    }
    return handler(path, init)
  })
  vi.stubGlobal('fetch', fetchSpy)
  return fetchSpy
}

describe('Projects Management', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    writeSessionToken('test-token')
  })

  it('shows loading state, renders projects list, and hides raw UUIDs', async () => {
    let resolveList!: (value: Response) => void
    setupFetchMock((path) => {
      if (path === '/projects') {
        return new Promise<Response>((resolve) => {
          resolveList = resolve
        })
      }
      return jsonResponse({ detail: 'Not found' }, 404)
    })

    window.history.replaceState({}, '', '/projects')
    render(<App />)

    expect(await screen.findByLabelText('Loading projects')).toBeInTheDocument()

    resolveList(jsonResponse({ items: [projectAlpha, projectBeta] }))

    const table = await screen.findByRole('table')
    expect(within(table).getByText('Support Assistant')).toBeInTheDocument()
    expect(within(table).getByText('Billing Summarizer')).toBeInTheDocument()
    expect(within(table).getByText('Owner')).toBeInTheDocument()
    expect(within(table).getByText('Collaborator')).toBeInTheDocument()
    expect(screen.queryByText(projectAlpha.id)).not.toBeInTheDocument()
  })

  it('renders empty project list state when user has no projects', async () => {
    setupFetchMock((path) => {
      if (path === '/projects') return jsonResponse({ items: [] })
      return jsonResponse({}, 404)
    })

    window.history.replaceState({}, '', '/projects')
    render(<App />)

    expect(await screen.findByRole('heading', { name: 'No projects yet' })).toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: 'Create project' }).length).toBeGreaterThan(0)
  })

  it('handles API failure on projects list and retries successfully', async () => {
    let attempts = 0
    setupFetchMock((path) => {
      if (path === '/projects') {
        attempts += 1
        if (attempts === 1) return jsonResponse({ detail: 'Database unavailable' }, 503)
        return jsonResponse({ items: [projectAlpha] })
      }
      return jsonResponse({}, 404)
    })

    const user = userEvent.setup()
    window.history.replaceState({}, '', '/projects')
    render(<App />)

    expect(await screen.findByRole('alert')).toHaveTextContent('Database unavailable')
    await user.click(screen.getByRole('button', { name: 'Retry' }))

    const table = await screen.findByRole('table')
    expect(within(table).getByText('Support Assistant')).toBeInTheDocument()
  })

  it('supports search, role filtering, sorting, and empty search results', async () => {
    setupFetchMock((path) => {
      if (path === '/projects') return jsonResponse({ items: [projectAlpha, projectBeta] })
      return jsonResponse({}, 404)
    })

    const user = userEvent.setup()
    window.history.replaceState({}, '', '/projects')
    render(<App />)

    await screen.findByRole('table')

    await user.type(screen.getByLabelText('Search projects'), 'Billing')
    const table = screen.getByRole('table')
    expect(within(table).queryByText('Support Assistant')).not.toBeInTheDocument()
    expect(within(table).getByText('Billing Summarizer')).toBeInTheDocument()
    expect(window.location.search).toContain('q=Billing')

    await user.selectOptions(screen.getByLabelText('Filter by role'), 'owner')
    expect(await screen.findByRole('heading', { name: 'No matching projects' })).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Clear filters' }))
    expect(within(screen.getByRole('table')).getByText('Support Assistant')).toBeInTheDocument()
  })

  it('validates, prevents duplicate submits, handles backend error, and creates a project', async () => {
    const createdProject: Project = {
      id: '33333333-3333-3333-3333-333333333333',
      name: 'Release Notes',
      description: 'Weekly changelog generator',
      owner_id: 'user-1',
      role: 'owner',
      created_at: '2026-02-12T10:00:00Z',
      updated_at: '2026-02-12T10:00:00Z',
    }

    let createCalls = 0
    let resolveCreate!: (res: Response) => void
    let failFirstCreate = true

    setupFetchMock((path, init) => {
      if (path === '/projects' && (!init?.method || init.method === 'GET')) {
        return jsonResponse({ items: [projectAlpha] })
      }
      if (path === '/projects' && init?.method === 'POST') {
        createCalls += 1
        if (failFirstCreate) {
          failFirstCreate = false
          return jsonResponse({ detail: 'Project name already exists' }, 422)
        }
        return new Promise<Response>((resolve) => {
          resolveCreate = resolve
        })
      }
      if (path === `/projects/${createdProject.id}`) {
        return jsonResponse(createdProject)
      }
      if (path === `/projects/${createdProject.id}/members`) {
        return jsonResponse({ items: [alphaMembers[0]] })
      }
      return jsonResponse({}, 404)
    })

    const user = userEvent.setup()
    window.history.replaceState({}, '', '/projects')
    render(<App />)

    await screen.findByRole('table')
    await user.click(screen.getByRole('button', { name: 'Create project' }))

    const dialog = await screen.findByRole('dialog', { name: 'Create project' })
    await user.click(within(dialog).getByRole('button', { name: 'Create project' }))
    expect(within(dialog).getByText('Enter a project name.')).toBeInTheDocument()
    expect(createCalls).toBe(0)

    await user.type(within(dialog).getByLabelText('Project name'), 'Release Notes')
    await user.type(within(dialog).getByLabelText(/Description/), 'Weekly changelog generator')

    await user.click(within(dialog).getByRole('button', { name: 'Create project' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Project name already exists')

    const submitBtn = within(dialog).getByRole('button', { name: 'Create project' })
    await user.click(submitBtn)
    expect(within(dialog).getByRole('button', { name: 'Creating…' })).toBeDisabled()
    await user.click(within(dialog).getByRole('button', { name: 'Creating…' }))
    expect(createCalls).toBe(2)

    resolveCreate(jsonResponse(createdProject, 201))

    await waitFor(() => {
      expect(window.location.pathname).toBe(`/projects/${createdProject.id}/overview`)
    })
    expect(await screen.findByRole('heading', { name: 'Release Notes' })).toBeInTheDocument()
  })

  it('navigates into overview, switches projects, and handles inaccessible/missing projects', async () => {
    setupFetchMock((path) => {
      if (path === '/projects') return jsonResponse({ items: [projectAlpha, projectBeta] })
      if (path === `/projects/${projectAlpha.id}`) return jsonResponse(projectAlpha)
      if (path === `/projects/${projectAlpha.id}/members`) return jsonResponse({ items: alphaMembers })
      if (path === `/projects/${projectBeta.id}`) return jsonResponse(projectBeta)
      if (path === `/projects/${projectBeta.id}/members`) return jsonResponse({ items: alphaMembers })
      if (path === '/projects/forbidden-id') {
        return jsonResponse({ detail: 'You are not a member of this project.' }, 403)
      }
      if (path === '/projects/forbidden-id/members') {
        return jsonResponse({ detail: 'You are not a member of this project.' }, 403)
      }
      return jsonResponse({}, 404)
    })

    const user = userEvent.setup()
    window.history.replaceState({}, '', '/projects')
    render(<App />)

    const table = await screen.findByRole('table')
    await user.click(within(table).getByRole('link', { name: 'Support Assistant' }))

    await waitFor(() => {
      expect(window.location.pathname).toBe(`/projects/${projectAlpha.id}/overview`)
    })
    expect(await screen.findByRole('heading', { name: 'Support Assistant' })).toBeInTheDocument()
    const metadata = screen.getByLabelText('Project metadata')
    expect(await within(metadata).findByText('Alex Rivera')).toBeInTheDocument()
    const workspaceSection = screen.getByRole('region', { name: 'Workspace' })
    expect(within(workspaceSection).getByRole('link', { name: /Prompts/ })).toHaveAttribute(
      'href',
      `/projects/${projectAlpha.id}/prompts`,
    )

    // Switch project using ProjectSwitcher
    await user.click(screen.getByRole('button', { name: 'Switch project' }))
    await user.click(screen.getByRole('menuitem', { name: /Billing Summarizer/ }))

    await waitFor(() => {
      expect(window.location.pathname).toBe(`/projects/${projectBeta.id}/overview`)
    })
    expect(await screen.findByRole('heading', { name: 'Billing Summarizer' })).toBeInTheDocument()

    // Navigate to inaccessible project
    act(() => {
      window.history.pushState({}, '', '/projects/forbidden-id/overview')
      window.dispatchEvent(new PopStateEvent('popstate'))
    })

    expect(await screen.findByRole('heading', { name: 'Access denied' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Back to projects' })).toHaveAttribute('href', '/projects')
  })

  it('allows owner to edit and delete project, and restricts collaborator in settings', async () => {
    let currentAlpha = { ...projectAlpha }

    setupFetchMock((path, init) => {
      if (path === '/projects') return jsonResponse({ items: [currentAlpha, projectBeta] })
      if (path === `/projects/${projectAlpha.id}` && (!init?.method || init.method === 'GET')) {
        return jsonResponse(currentAlpha)
      }
      if (path === `/projects/${projectAlpha.id}` && init?.method === 'PATCH') {
        const body = JSON.parse(init.body as string) as { name?: string; description?: string | null }
        if (body.name === 'Forbidden Name') {
          return jsonResponse({ detail: 'Insufficient permissions' }, 403)
        }
        currentAlpha = {
          ...currentAlpha,
          name: body.name ?? currentAlpha.name,
          description: body.description ?? null,
        }
        return jsonResponse(currentAlpha)
      }
      if (path === `/projects/${projectAlpha.id}` && init?.method === 'DELETE') {
        return jsonResponse({ status: 'deleted', project_id: projectAlpha.id })
      }
      if (path === `/projects/${projectBeta.id}`) return jsonResponse(projectBeta)
      return jsonResponse({}, 404)
    })

    const user = userEvent.setup()
    window.history.replaceState({}, '', `/projects/${projectAlpha.id}/settings`)
    render(<App />)

    const nameInput = await screen.findByLabelText('Project name')
    await waitFor(() => expect(nameInput).toBeEnabled())
    await user.clear(nameInput)
    await user.type(nameInput, 'Forbidden Name')
    await user.click(screen.getByRole('button', { name: 'Save changes' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Insufficient permissions')

    await user.clear(nameInput)
    await user.type(nameInput, 'Support Assistant v2')
    await user.click(screen.getByRole('button', { name: 'Save changes' }))
    expect(await screen.findByText('Project details updated.')).toBeInTheDocument()

    // Delete project with explicit confirmation
    await user.click(screen.getByRole('button', { name: 'Delete project' }))
    const confirmDialog = screen.getByRole('dialog', { name: /Delete Support Assistant v2\?/ })
    await user.click(within(confirmDialog).getByRole('button', { name: 'Delete project' }))

    await waitFor(() => {
      expect(window.location.pathname).toBe('/projects')
    })

    // Collaborator view on projectBeta settings
    act(() => {
      window.history.pushState({}, '', `/projects/${projectBeta.id}/settings`)
      window.dispatchEvent(new PopStateEvent('popstate'))
    })

    expect(
      await screen.findByText(/Only project owners can update project details or delete this project/),
    ).toBeInTheDocument()
    expect(screen.getByLabelText('Project name')).toBeDisabled()
    expect(screen.queryByRole('button', { name: 'Save changes' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Delete project' })).not.toBeInTheDocument()
  })

  it('logs out and redirects to login when session expires (401)', async () => {
    setupFetchMock((path) => {
      if (path === '/projects') return jsonResponse({ detail: 'Token expired' }, 401)
      return jsonResponse({}, 401)
    })

    window.history.replaceState({}, '', '/projects')
    render(<App />)

    await waitFor(() => {
      expect(window.location.pathname).toBe('/login')
    })
  })

  it('supports theme toggling and mobile navigation drawer', async () => {
    setupFetchMock((path) => {
      if (path === '/projects') return jsonResponse({ items: [projectAlpha] })
      return jsonResponse({}, 404)
    })

    const user = userEvent.setup()
    window.history.replaceState({}, '', '/projects')
    render(<App />)

    await screen.findByRole('table')
    const themeButton = screen.getByRole('button', { name: /Use (dark|light) theme/ })
    const initialTheme = document.documentElement.dataset.theme
    await user.click(themeButton)
    expect(document.documentElement.dataset.theme).not.toBe(initialTheme)

    await user.click(screen.getByRole('button', { name: 'Open navigation' }))
    expect(document.querySelector('.shell-sidebar-layer.is-open')).toBeInTheDocument()
    await user.click(screen.getAllByRole('button', { name: 'Close navigation' })[0])
    expect(document.querySelector('.shell-sidebar-layer.is-open')).not.toBeInTheDocument()
  })

  it('allows owner to view, add, and remove collaborators, and restricts collaborator on Team page', async () => {
    let membersList = [...alphaMembers]
    const newMember: ProjectMember = {
      user_id: 'user-3',
      email: 'new@pucket.dev',
      full_name: 'Jordan Kim',
      role: 'collaborator',
      joined_at: '2026-02-15T10:00:00Z',
    }

    setupFetchMock((path, init) => {
      if (path === '/projects') return jsonResponse({ items: [projectAlpha, projectBeta] })
      if (path === `/projects/${projectAlpha.id}`) return jsonResponse(projectAlpha)
      if (path === `/projects/${projectAlpha.id}/members` && (!init?.method || init.method === 'GET')) {
        return jsonResponse({ items: membersList })
      }
      if (path === `/projects/${projectAlpha.id}/members` && init?.method === 'POST') {
        const body = JSON.parse(init.body as string) as { email: string }
        if (body.email === 'missing@pucket.dev') {
          return jsonResponse({ detail: "User with email 'missing@pucket.dev' not found." }, 404)
        }
        membersList = [...membersList, newMember]
        return jsonResponse(newMember, 201)
      }
      if (path === `/projects/${projectAlpha.id}/members/${newMember.user_id}` && init?.method === 'DELETE') {
        membersList = membersList.filter((m) => m.user_id !== newMember.user_id)
        return jsonResponse({ status: 'removed', user_id: newMember.user_id })
      }
      if (path === `/projects/${projectBeta.id}`) return jsonResponse(projectBeta)
      if (path === `/projects/${projectBeta.id}/members`) return jsonResponse({ items: alphaMembers })
      return jsonResponse({}, 404)
    })

    const user = userEvent.setup()
    window.history.replaceState({}, '', `/projects/${projectAlpha.id}/team`)
    render(<App />)

    const table = await screen.findByRole('table')
    expect(within(table).getByText('Sam Lee')).toBeInTheDocument()
    // Owner row should not have a Remove button; only collaborator row has one
    expect(within(table).getAllByRole('button', { name: 'Remove' })).toHaveLength(1)

    // Validation check
    await user.click(screen.getByRole('button', { name: 'Add collaborator' }))
    expect(screen.getByText('Enter a collaborator email address.')).toBeInTheDocument()

    // Backend 404 error check
    const emailInput = screen.getByLabelText('Collaborator email')
    await user.type(emailInput, 'missing@pucket.dev')
    await user.click(screen.getByRole('button', { name: 'Add collaborator' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(
      "User with email 'missing@pucket.dev' not found.",
    )

    // Successful add
    await user.clear(emailInput)
    await user.type(emailInput, 'new@pucket.dev')
    await user.click(screen.getByRole('button', { name: 'Add collaborator' }))
    expect(await screen.findByText('Added Jordan Kim as a collaborator.')).toBeInTheDocument()
    expect(within(screen.getByRole('table')).getByText('Jordan Kim')).toBeInTheDocument()

    // Remove collaborator with confirmation modal
    const removeButtons = within(screen.getByRole('table')).getAllByRole('button', { name: 'Remove' })
    await user.click(removeButtons[1])
    const confirmDialog = await screen.findByRole('dialog', { name: /Remove Jordan Kim\?/ })
    await user.click(within(confirmDialog).getByRole('button', { name: 'Remove collaborator' }))

    await waitFor(() => {
      expect(within(screen.getByRole('table')).queryByText('Jordan Kim')).not.toBeInTheDocument()
    })

    // Collaborator view on projectBeta team page
    act(() => {
      window.history.pushState({}, '', `/projects/${projectBeta.id}/team`)
      window.dispatchEvent(new PopStateEvent('popstate'))
    })

    expect(
      await screen.findByText(/Only project owners can add or remove collaborators/),
    ).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Add collaborator' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Remove' })).not.toBeInTheDocument()
  })
})
