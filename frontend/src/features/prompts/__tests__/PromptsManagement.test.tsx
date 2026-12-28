import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../../../App'
import { writeSessionToken } from '../../auth/sessionStorage'
import type { Project } from '../../projects/api/projectApi'
import type { PromptDetail, PromptSummary } from '../api/promptApi'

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
  owner_id: 'user-1',
  role: 'collaborator',
  created_at: '2026-02-03T10:00:00Z',
  updated_at: '2026-02-05T12:00:00Z',
}

const promptOne: PromptSummary = {
  project_id: projectAlpha.id,
  name: 'triage-classifier',
  archived: false,
  latest_version: 4,
  labels: { production: 3, candidate: 4 },
  created_at: '2026-02-01T10:00:00Z',
  updated_at: '2026-02-12T15:30:00Z',
}

const promptTwo: PromptSummary = {
  project_id: projectAlpha.id,
  name: 'refund-responder',
  archived: false,
  latest_version: 2,
  labels: {},
  created_at: '2026-02-02T10:00:00Z',
  updated_at: '2026-02-10T09:00:00Z',
}

const promptBetaOnly: PromptSummary = {
  project_id: projectBeta.id,
  name: 'invoice-parser',
  archived: false,
  latest_version: 1,
  labels: { production: 1 },
  created_at: '2026-02-04T10:00:00Z',
  updated_at: '2026-02-11T10:00:00Z',
}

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
    if (path === '/projects') {
      return jsonResponse({ items: [projectAlpha, projectBeta] })
    }
    return handler(path, init)
  })
  vi.stubGlobal('fetch', fetchSpy)
  return fetchSpy
}

describe('Prompts Management', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    writeSessionToken('test-token')
  })

  it('shows loading state, renders prompts table, and supports server pagination', async () => {
    const user = userEvent.setup()
    let resolvePage1!: (value: Response) => void

    const fetchSpy = setupFetchMock((path) => {
      if (path === `/projects/${projectAlpha.id}/prompts?page=1&page_size=20&include_archived=false`) {
        return new Promise<Response>((resolve) => {
          resolvePage1 = resolve
        })
      }
      if (path === `/projects/${projectAlpha.id}/prompts?page=2&page_size=20&include_archived=false`) {
        return jsonResponse({
          items: [promptTwo],
          pagination: { page: 2, page_size: 20, total_items: 21, total_pages: 2 },
        })
      }
      return jsonResponse({ detail: 'Not found' }, 404)
    })

    window.history.replaceState({}, '', `/projects/${projectAlpha.id}/prompts`)
    render(<App />)

    expect(await screen.findByLabelText('Loading prompts')).toBeInTheDocument()

    resolvePage1(
      jsonResponse({
        items: [promptOne],
        pagination: { page: 1, page_size: 20, total_items: 21, total_pages: 2 },
      }),
    )

    const table = await screen.findByRole('table')
    expect(within(table).getByText('triage-classifier')).toBeInTheDocument()
    expect(within(table).getByRole('cell', { name: 'v4' })).toBeInTheDocument()
    expect(within(table).getByText('production')).toBeInTheDocument()
    expect(screen.getByText('Page 1 of 2 · 21 prompts')).toBeInTheDocument()
    expect(
      screen.getByText(/Search, label filter, and sort apply to the 1 prompts on this page/i),
    ).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Next' }))

    await waitFor(() => {
      expect(screen.getByText('refund-responder')).toBeInTheDocument()
    })
    expect(window.location.search).toContain('page=2')
    expect(fetchSpy).toHaveBeenCalledWith(
      expect.stringContaining(`/projects/${projectAlpha.id}/prompts?page=2`),
      expect.any(Object),
    )
  })

  it('renders empty project state and handles API errors with retry', async () => {
    const user = userEvent.setup()
    let attempt = 0

    setupFetchMock((path) => {
      if (path.startsWith(`/projects/${projectAlpha.id}/prompts`)) {
        attempt += 1
        if (attempt === 1) {
          return jsonResponse({ detail: 'Database temporarily unavailable' }, 500)
        }
        return jsonResponse({
          items: [],
          pagination: { page: 1, page_size: 20, total_items: 0, total_pages: 0 },
        })
      }
      return jsonResponse({ detail: 'Not found' }, 404)
    })

    window.history.replaceState({}, '', `/projects/${projectAlpha.id}/prompts`)
    render(<App />)

    expect(await screen.findByText('Could not load prompts')).toBeInTheDocument()
    expect(screen.getByText('Database temporarily unavailable')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Retry' }))

    expect(await screen.findByText('No prompts yet')).toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: 'New prompt' }).length).toBeGreaterThanOrEqual(1)
  })

  it('supports search, label filtering, sorting, show archived toggle, and clearing filters', async () => {
    const user = userEvent.setup()

    setupFetchMock((path) => {
      if (path.includes('include_archived=true')) {
        return jsonResponse({
          items: [
            promptOne,
            { ...promptTwo, archived: true },
          ],
          pagination: { page: 1, page_size: 20, total_items: 2, total_pages: 1 },
        })
      }
      if (path.startsWith(`/projects/${projectAlpha.id}/prompts`)) {
        return jsonResponse({
          items: [promptOne, promptTwo],
          pagination: { page: 1, page_size: 20, total_items: 2, total_pages: 1 },
        })
      }
      return jsonResponse({ detail: 'Not found' }, 404)
    })

    window.history.replaceState({}, '', `/projects/${projectAlpha.id}/prompts`)
    render(<App />)

    await screen.findByText('triage-classifier')
    expect(screen.getByText('refund-responder')).toBeInTheDocument()

    const searchInput = screen.getByPlaceholderText('Search prompts by name…')
    await user.type(searchInput, 'refund')

    expect(screen.queryByText('triage-classifier')).not.toBeInTheDocument()
    expect(screen.getByText('refund-responder')).toBeInTheDocument()
    expect(window.location.search).toContain('q=refund')

    await user.clear(searchInput)
    await user.click(screen.getByRole('button', { name: /production/i }))
    expect(screen.getByText('triage-classifier')).toBeInTheDocument()
    expect(screen.queryByText('refund-responder')).not.toBeInTheDocument()
    expect(screen.getByText('Showing 1 of 2 prompts')).toBeInTheDocument()

    await user.click(screen.getAllByRole('button', { name: 'Clear filters' })[0])
    expect(screen.getByText('refund-responder')).toBeInTheDocument()

    await user.click(screen.getByRole('combobox', { name: 'Sort' }))
    await user.click(within(screen.getByRole('listbox')).getByRole('option', { name: 'Name (A–Z)' }))
    const rows = screen.getAllByRole('row').slice(1)
    expect(within(rows[0]).getByText('refund-responder')).toBeInTheDocument()
    expect(within(rows[1]).getByText('triage-classifier')).toBeInTheDocument()

    await user.click(screen.getByRole('switch', { name: 'Show archived' }))
    expect(await screen.findByText('Archived')).toBeInTheDocument()
    expect(window.location.search).toContain('include_archived=true')

    await user.click(screen.getByRole('combobox', { name: 'Per page' }))
    await user.click(within(screen.getByRole('listbox')).getByRole('option', { name: '50' }))
    expect(window.location.search).toContain('page_size=50')

    await user.type(searchInput, 'nonexistent')
    expect(await screen.findByText('No prompts match your filters')).toBeInTheDocument()

    await user.click(screen.getAllByRole('button', { name: 'Clear filters' })[0])
    expect(await screen.findByText('triage-classifier')).toBeInTheDocument()
  })

  it('validates prompt creation, prevents duplicate submissions, handles 409 error, and navigates on success', async () => {
    const user = userEvent.setup()
    let createCallCount = 0
    let resolveCreate!: (value: Response) => void

    setupFetchMock((path, init) => {
      if (path.startsWith(`/projects/${projectAlpha.id}/prompts?`)) {
        return jsonResponse({
          items: [promptOne],
          pagination: { page: 1, page_size: 20, total_items: 1, total_pages: 1 },
        })
      }
      if (path === `/projects/${projectAlpha.id}/prompts` && init?.method === 'POST') {
        createCallCount += 1
        if (createCallCount === 1) {
          return jsonResponse({ detail: "Prompt 'triage-classifier' already exists." }, 409)
        }
        return new Promise<Response>((resolve) => {
          resolveCreate = resolve
        })
      }
      if (path.startsWith(`/projects/${projectAlpha.id}/prompts/code-reviewer/versions?`)) {
        return jsonResponse({
          items: [
            {
              id: 'ver-1',
              version_number: 1,
              change_summary: 'Initial prompt version',
              created_by: 'user-1',
              created_at: '2026-02-15T10:00:00Z',
              created_by_type: 'user',
            },
          ],
          pagination: { page: 1, page_size: 20, total_items: 1, total_pages: 1 },
        })
      }
      if (path === `/projects/${projectAlpha.id}/prompts/code-reviewer/versions/1`) {
        return jsonResponse({
          id: 'ver-1',
          prompt_name: 'code-reviewer',
          version_number: 1,
          template: 'Hello {{name}}',
          config: {},
          change_summary: 'Initial prompt version',
          created_by: 'user-1',
          created_at: '2026-02-15T10:00:00Z',
          created_by_type: 'user',
        })
      }
      return jsonResponse({ detail: 'Not found' }, 404)
    })

    window.history.replaceState({}, '', `/projects/${projectAlpha.id}/prompts`)
    render(<App />)

    await screen.findByText('triage-classifier')
    await user.click(screen.getByRole('button', { name: 'New prompt' }))

    const dialog = await screen.findByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: 'Create prompt' }))
    expect(within(dialog).getByText('Enter a prompt name.')).toBeInTheDocument()

    await user.type(within(dialog).getByLabelText('Prompt name'), 'Invalid Name!')
    expect(within(dialog).getByRole('button', { name: /Use invalid-name/i })).toBeInTheDocument()
    await user.type(within(dialog).getByLabelText('Initial template'), 'Hello {{name}}')
    await user.click(within(dialog).getByRole('button', { name: 'Create prompt' }))
    expect(
      within(dialog).getByText(/Use lowercase letters, numbers, and single hyphens/i),
    ).toBeInTheDocument()

    const nameInput = within(dialog).getByLabelText('Prompt name')
    await user.clear(nameInput)
    await user.type(nameInput, 'triage-classifier')
    await user.click(within(dialog).getByRole('button', { name: 'Create prompt' }))

    expect(
      await within(dialog).findByText("Prompt 'triage-classifier' already exists."),
    ).toBeInTheDocument()

    await user.clear(nameInput)
    await user.type(nameInput, 'code-reviewer')
    await user.type(within(dialog).getByLabelText(/Labels/i), 'candidate')

    const submitBtn = within(dialog).getByRole('button', { name: 'Create prompt' })
    await user.click(submitBtn)
    expect(within(dialog).getByRole('button', { name: 'Creating…' })).toBeDisabled()
    expect(createCallCount).toBe(2)

    const createdPrompt: PromptDetail = {
      project_id: projectAlpha.id,
      name: 'code-reviewer',
      archived: false,
      created_at: '2026-02-15T10:00:00Z',
      updated_at: '2026-02-15T10:00:00Z',
      labels: { candidate: 1 },
      versions: [
        {
          version: 1,
          template: 'Hello {{name}}',
          config: {},
          created_at: '2026-02-15T10:00:00Z',
        },
      ],
    }
    resolveCreate(jsonResponse(createdPrompt, 201))

    await waitFor(() => {
      expect(window.location.pathname).toBe(`/projects/${projectAlpha.id}/prompts/code-reviewer`)
    })
    const templateEl = await screen.findByLabelText('Prompt template')
    await waitFor(() => {
      expect(templateEl).toHaveValue('Hello {{name}}')
    })
  })

  it('warns before archiving a labeled prompt and archives an unlabeled prompt with confirmation', async () => {
    const user = userEvent.setup()
    let archived = false

    setupFetchMock((path, init) => {
      if (path.startsWith(`/projects/${projectAlpha.id}/prompts?`)) {
        return jsonResponse({
          items: archived ? [promptOne] : [promptOne, promptTwo],
          pagination: { page: 1, page_size: 20, total_items: archived ? 1 : 2, total_pages: 1 },
        })
      }
      if (
        path === `/projects/${projectAlpha.id}/prompts/${promptTwo.name}` &&
        init?.method === 'DELETE'
      ) {
        archived = true
        return jsonResponse({
          status: 'archived',
          project_id: projectAlpha.id,
          prompt_name: promptTwo.name,
          archived_at: '2026-02-16T10:00:00Z',
        })
      }
      return jsonResponse({ detail: 'Not found' }, 404)
    })

    window.history.replaceState({}, '', `/projects/${projectAlpha.id}/prompts`)
    render(<App />)

    await screen.findByText('refund-responder')

    // Action menu should not contain Manage labels
    await user.click(screen.getByRole('button', { name: `Actions for ${promptOne.name}` }))
    expect(screen.queryByRole('menuitem', { name: 'Manage labels' })).not.toBeInTheDocument()

    // Prompt with active labels warns before archiving
    await user.click(screen.getByRole('menuitem', { name: 'Archive prompt' }))
    const warnDialog = await screen.findByRole('dialog')
    expect(within(warnDialog).getByText(/Remove all active labels before archiving/i)).toBeInTheDocument()
    expect(within(warnDialog).getByRole('button', { name: 'Archive prompt' })).toBeDisabled()
    await user.click(within(warnDialog).getByRole('button', { name: 'Cancel' }))

    // Archive promptTwo
    await user.click(screen.getByRole('button', { name: `Actions for ${promptTwo.name}` }))
    await user.click(screen.getByRole('menuitem', { name: 'Archive prompt' }))
    const archiveDialog = await screen.findByRole('dialog')
    await user.click(within(archiveDialog).getByRole('button', { name: 'Archive prompt' }))

    await waitFor(() => {
      expect(screen.queryByText('refund-responder')).not.toBeInTheDocument()
    })
  })

  it('refreshes prompts and clears stale data when switching projects', async () => {
    const user = userEvent.setup()

    setupFetchMock((path) => {
      if (path.startsWith(`/projects/${projectAlpha.id}/prompts`)) {
        return jsonResponse({
          items: [promptOne],
          pagination: { page: 1, page_size: 20, total_items: 1, total_pages: 1 },
        })
      }
      if (path.startsWith(`/projects/${projectBeta.id}/prompts?`)) {
        return jsonResponse({
          items: [promptBetaOnly],
          pagination: { page: 1, page_size: 20, total_items: 1, total_pages: 1 },
        })
      }
      if (path.startsWith(`/projects/${projectBeta.id}/prompts/invoice-parser/versions?`)) {
        return jsonResponse({
          items: [
            {
              id: 'beta-v1',
              version_number: 1,
              change_summary: 'Initial prompt version',
              created_by: 'user-1',
              created_at: '2026-02-04T10:00:00Z',
              created_by_type: 'user',
            },
          ],
          pagination: { page: 1, page_size: 20, total_items: 1, total_pages: 1 },
        })
      }
      if (path === `/projects/${projectBeta.id}/prompts/invoice-parser/versions/1`) {
        return jsonResponse({
          id: 'beta-v1',
          prompt_name: 'invoice-parser',
          version_number: 1,
          template: 'Parse {{invoice}}',
          config: {},
          change_summary: 'Initial prompt version',
          created_by: 'user-1',
          created_at: '2026-02-04T10:00:00Z',
          created_by_type: 'user',
        })
      }
      if (path === `/projects/${projectBeta.id}`) {
        return jsonResponse(projectBeta)
      }
      if (path === `/projects/${projectBeta.id}/members`) {
        return jsonResponse({ items: [] })
      }
      return jsonResponse({ detail: 'Not found' }, 404)
    })

    window.history.replaceState({}, '', `/projects/${projectAlpha.id}/prompts`)
    render(<App />)

    expect(await screen.findByText('triage-classifier')).toBeInTheDocument()

    // Switch project via ProjectSwitcher -> Overview -> Prompts
    await user.click(screen.getByRole('button', { name: 'Switch project' }))
    await user.click(screen.getByRole('menuitem', { name: /Billing Summarizer/i }))

    await waitFor(() => {
      expect(window.location.pathname).toBe(`/projects/${projectBeta.id}/overview`)
    })

    const nav = screen.getByRole('navigation', { name: 'Workspace sections' })
    await user.click(within(nav).getByRole('link', { name: 'Prompts' }))

    expect(await screen.findByText('invoice-parser')).toBeInTheDocument()
    expect(screen.queryByText('triage-classifier')).not.toBeInTheDocument()

    // Clicking anywhere on the row navigates to the prompt detail page
    await user.click(screen.getByRole('cell', { name: 'v1' }))
    await waitFor(() => {
      expect(window.location.pathname).toBe(`/projects/${projectBeta.id}/prompts/invoice-parser`)
    })
  })

  it('renders PromptDetailPage with editor, saves new version, lists versions, and compares diffs', async () => {
    const user = userEvent.setup()
    let versionsList = [
      {
        id: 'ver-2',
        version_number: 2,
        change_summary: 'Added tone instruction',
        created_by: 'user-1',
        created_at: '2026-02-12T15:30:00Z',
        created_by_type: 'user',
      },
      {
        id: 'ver-1',
        version_number: 1,
        change_summary: 'Initial prompt version',
        created_by: 'user-1',
        created_at: '2026-02-01T10:00:00Z',
        created_by_type: 'user',
      },
    ]

    setupFetchMock((path, init) => {
      if (path.startsWith(`/projects/${projectAlpha.id}/prompts?`)) {
        return jsonResponse({
          items: [
            {
              ...promptOne,
              latest_version: versionsList[0].version_number,
              labels: { production: 2 },
            },
          ],
          pagination: { page: 1, page_size: 100, total_items: 1, total_pages: 1 },
        })
      }
      if (path.startsWith(`/projects/${projectAlpha.id}/prompts/triage-classifier/versions?`)) {
        return jsonResponse({
          items: versionsList,
          pagination: { page: 1, page_size: 20, total_items: versionsList.length, total_pages: 1 },
        })
      }
      if (path === `/projects/${projectAlpha.id}/prompts/triage-classifier/versions/2`) {
        return jsonResponse({
          id: 'ver-2',
          prompt_name: 'triage-classifier',
          version_number: 2,
          template: 'Classify {{ticket}} politely.',
          config: { temperature: 0.2 },
          change_summary: 'Added tone instruction',
          created_by: 'user-1',
          created_at: '2026-02-12T15:30:00Z',
          created_by_type: 'user',
        })
      }
      if (path === `/projects/${projectAlpha.id}/prompts/triage-classifier/versions/3`) {
        return jsonResponse({
          id: 'ver-3',
          prompt_name: 'triage-classifier',
          version_number: 3,
          template: 'Classify {{ticket}} with {{urgency}}.',
          config: { temperature: 0.1 },
          change_summary: 'Added urgency variable',
          created_by: 'user-1',
          created_at: '2026-02-13T10:00:00Z',
          created_by_type: 'user',
        })
      }
      if (
        path === `/projects/${projectAlpha.id}/prompts/triage-classifier/versions` &&
        init?.method === 'POST'
      ) {
        versionsList = [
          {
            id: 'ver-3',
            version_number: 3,
            change_summary: 'Added urgency variable',
            created_by: 'user-1',
            created_at: '2026-02-13T10:00:00Z',
            created_by_type: 'user',
          },
          ...versionsList,
        ]
        return jsonResponse(
          {
            id: 'ver-3',
            prompt_name: 'triage-classifier',
            version_number: 3,
            template: 'Classify {{ticket}} with {{urgency}}.',
            config: { temperature: 0.1 },
            change_summary: 'Added urgency variable',
            created_by: 'user-1',
            created_at: '2026-02-13T10:00:00Z',
            created_by_type: 'user',
          },
          201,
        )
      }
      if (path.startsWith(`/projects/${projectAlpha.id}/prompts/triage-classifier/versions/compare`)) {
        return jsonResponse({
          project_id: projectAlpha.id,
          prompt_name: 'triage-classifier',
          has_changes: true,
          base: {
            ref: '2',
            resolved_by: 'version',
            version_number: 2,
            template: 'Classify {{ticket}} politely.',
            config: { temperature: 0.2 },
            change_summary: 'Added tone instruction',
            created_by: 'user-1',
            created_at: '2026-02-12T15:30:00Z',
            created_by_type: 'user',
          },
          target: {
            ref: '3',
            resolved_by: 'version',
            version_number: 3,
            template: 'Classify {{ticket}} with {{urgency}}.',
            config: { temperature: 0.1 },
            change_summary: 'Added urgency variable',
            created_by: 'user-1',
            created_at: '2026-02-13T10:00:00Z',
            created_by_type: 'user',
          },
          template_diff: {
            has_changes: true,
            whitespace_only_changes: false,
            unified_diff: '',
            lines: [
              { type: 'removed', content: 'Classify {{ticket}} politely.', base_line: 1, target_line: null },
              { type: 'added', content: 'Classify {{ticket}} with {{urgency}}.', base_line: null, target_line: 1 },
            ],
            added_lines: 1,
            removed_lines: 1,
            unchanged_lines: 0,
          },
          config_diff: {
            has_changes: true,
            added: {},
            removed: {},
            changed: {
              temperature: { base: 0.2, target: 0.1 },
            },
          },
        })
      }
      if (path.startsWith(`/projects/${projectAlpha.id}/prompts/triage-classifier/labels/`)) {
        if (init?.method === 'PUT') {
          return jsonResponse({
            status: 'assigned',
            project_id: projectAlpha.id,
            prompt_name: 'triage-classifier',
            label_value: 'candidate',
            version_number: 3,
          })
        }
        if (init?.method === 'DELETE') {
          return jsonResponse({
            status: 'deleted',
            project_id: projectAlpha.id,
            prompt_name: 'triage-classifier',
            label_value: 'candidate',
          })
        }
      }
      return jsonResponse({ detail: 'Not found' }, 404)
    })

    window.history.replaceState({}, '', `/projects/${projectAlpha.id}/prompts/triage-classifier`)
    render(<App />)

    const templateField = await screen.findByLabelText('Prompt template')
    await waitFor(() => {
      expect(templateField).toHaveValue('Classify {{ticket}} politely.')
    })
    expect(screen.getByText('ticket')).toBeInTheDocument()

    await user.clear(templateField)
    await user.click(templateField)
    await user.paste('Classify {{ticket}} with {{urgency}}.')
    expect(screen.getByText('urgency')).toBeInTheDocument()

    await user.type(screen.getByLabelText(/Change summary/i), 'Added urgency variable')
    await user.click(screen.getByRole('button', { name: 'Save as v3' }))

    expect(await screen.findByText(/Saved version/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Compare with v2' })).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Compare with v2' }))
    expect(await screen.findByText('Template diff')).toBeInTheDocument()
    expect(screen.getByText('Configuration changes')).toBeInTheDocument()
    expect(screen.getByText('temperature')).toBeInTheDocument()

    await user.click(screen.getByRole('tab', { name: /Versions/i }))
    expect(await screen.findByText('Added urgency variable')).toBeInTheDocument()

    await user.click(screen.getByRole('tab', { name: /Labels/i }))
    await user.type(screen.getByLabelText('Label name'), 'candidate')
    await user.click(screen.getByRole('button', { name: 'Assign label' }))
    expect(await screen.findByText('Assigned "candidate" to v3.')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Remove label candidate' }))
    await waitFor(() => {
      expect(screen.getByText('Removed label "candidate".')).toBeInTheDocument()
    })
  })
})
