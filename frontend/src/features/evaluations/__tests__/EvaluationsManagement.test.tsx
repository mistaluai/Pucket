import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../../../App'
import { writeSessionToken } from '../../auth/sessionStorage'
import type { Project } from '../../projects/api/projectApi'
import type { EvaluationSchema } from '../api/evaluationApi'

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

const schemaOne: EvaluationSchema = {
  id: '33333333-3333-3333-3333-333333333331',
  project_id: projectAlpha.id,
  name: 'quality-review',
  latest_version: 2,
  fields: {
    type: 'object',
    properties: {
      accuracy: { type: 'number', minimum: 0, maximum: 1 },
      passed: { type: 'boolean' },
    },
  },
  created_at: '2026-02-01T10:00:00Z',
  updated_at: '2026-02-12T15:30:00Z',
  archived_at: null,
}

const schemaTwo: EvaluationSchema = {
  id: '33333333-3333-3333-3333-333333333332',
  project_id: projectAlpha.id,
  name: 'safety-check',
  latest_version: 1,
  fields: {
    type: 'object',
    properties: {
      toxicity: { type: 'number', minimum: 0, maximum: 1 },
    },
  },
  created_at: '2026-02-02T10:00:00Z',
  updated_at: '2026-02-10T09:00:00Z',
  archived_at: null,
}

const schemaBeta: EvaluationSchema = {
  id: '33333333-3333-3333-3333-333333333399',
  project_id: projectBeta.id,
  name: 'invoice-accuracy',
  latest_version: 1,
  fields: {
    type: 'object',
    properties: {
      exact_match: { type: 'boolean' },
    },
  },
  created_at: '2026-02-04T10:00:00Z',
  updated_at: '2026-02-11T10:00:00Z',
  archived_at: null,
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

describe('Evaluations Management', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    writeSessionToken('test-token')
  })

  it('shows loading state, renders evaluation schemas table, and supports cursor pagination', async () => {
    const user = userEvent.setup()
    let resolvePage1!: (value: Response) => void

    setupFetchMock((path) => {
      if (
        path ===
        `/projects/${projectAlpha.id}/evaluation-schemas?include_archived=false&limit=50`
      ) {
        return new Promise<Response>((resolve) => {
          resolvePage1 = resolve
        })
      }
      if (
        path ===
        `/projects/${projectAlpha.id}/evaluation-schemas?include_archived=false&cursor=cursor-1&limit=50`
      ) {
        return jsonResponse({
          items: [schemaTwo],
          next_cursor: null,
        })
      }
      if (path === `/projects/${projectAlpha.id}/evaluation-schemas/${schemaOne.id}`) {
        return jsonResponse(schemaOne)
      }
      return jsonResponse({ detail: 'Not found' }, 404)
    })

    window.history.replaceState({}, '', `/projects/${projectAlpha.id}/evaluations`)
    render(<App />)

    expect(await screen.findByLabelText('Loading evaluations')).toBeInTheDocument()

    resolvePage1(jsonResponse({ items: [schemaOne], next_cursor: 'cursor-1' }))

    expect(await screen.findByRole('link', { name: 'quality-review' })).toBeInTheDocument()
    expect(screen.getByText('v2')).toBeInTheDocument()

    const loadMoreBtn = screen.getByRole('button', { name: 'Load more' })
    await user.click(loadMoreBtn)

    expect(await screen.findByRole('link', { name: 'safety-check' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Load more' })).not.toBeInTheDocument()

    // Clicking the table row navigates to the schema detail page
    const row = screen.getByRole('link', { name: 'quality-review' }).closest('tr')
    expect(row).not.toBeNull()
    await user.click(within(row!).getByText('v2'))
    expect(await screen.findByRole('heading', { name: 'quality-review' })).toBeInTheDocument()
  })

  it('renders empty state and handles API failure with retry', async () => {
    const user = userEvent.setup()
    let attempt = 0

    setupFetchMock((path) => {
      if (path.startsWith(`/projects/${projectAlpha.id}/evaluation-schemas`)) {
        attempt += 1
        if (attempt === 1) {
          return jsonResponse({ detail: 'Service unavailable' }, 503)
        }
        return jsonResponse({ items: [], next_cursor: null })
      }
      if (path === `/projects/${projectAlpha.id}/evaluation-schemas/${schemaOne.id}`) {
        return jsonResponse(schemaOne)
      }
      return jsonResponse({ detail: 'Not found' }, 404)
    })

    window.history.replaceState({}, '', `/projects/${projectAlpha.id}/evaluations`)
    render(<App />)

    expect(await screen.findByRole('alert')).toHaveTextContent('Service unavailable')
    await user.click(screen.getByRole('button', { name: 'Retry' }))

    expect(await screen.findByText('No evaluation schemas yet')).toBeInTheDocument()
  })

  it('validates schema creation, prevents duplicate submits, handles 409 conflict, and navigates on success', async () => {
    const user = userEvent.setup()
    let resolveCreate!: (value: Response) => void
    let createCalls = 0

    const createdSchema: EvaluationSchema = {
      ...schemaOne,
      id: '33333333-3333-3333-3333-333333333355',
      name: 'helpfulness',
      latest_version: 1,
    }

    setupFetchMock((path, init) => {
      if (
        path ===
          `/projects/${projectAlpha.id}/evaluation-schemas?include_archived=false&limit=50` &&
        (!init?.method || init.method === 'GET')
      ) {
        return jsonResponse({ items: [schemaOne], next_cursor: null })
      }
      if (
        path === `/projects/${projectAlpha.id}/evaluation-schemas` &&
        init?.method === 'POST'
      ) {
        createCalls += 1
        const body = JSON.parse(String(init.body)) as { name: string }
        if (body.name === 'quality-review') {
          return jsonResponse(
            { detail: "Evaluation schema 'quality-review' already exists." },
            409,
          )
        }
        return new Promise<Response>((resolve) => {
          resolveCreate = resolve
        })
      }
      if (path === `/projects/${projectAlpha.id}/evaluation-schemas/${createdSchema.id}`) {
        return jsonResponse(createdSchema)
      }
      if (path.startsWith(`/projects/${projectAlpha.id}/runs`)) {
        return jsonResponse({ items: [], next_cursor: null })
      }
      if (path === `/projects/${projectAlpha.id}/evaluation-schemas/${schemaOne.id}`) {
        return jsonResponse(schemaOne)
      }
      return jsonResponse({ detail: 'Not found' }, 404)
    })

    window.history.replaceState({}, '', `/projects/${projectAlpha.id}/evaluations`)
    render(<App />)

    await screen.findByRole('link', { name: 'quality-review' })
    await user.click(screen.getByRole('button', { name: 'Create evaluation schema' }))

    const dialog = screen.getByRole('dialog', { name: 'Create evaluation schema' })
    await user.click(
      within(dialog).getByRole('button', { name: 'Create evaluation schema' }),
    )
    expect(
      within(dialog).getByText('Enter an evaluation schema name.'),
    ).toBeInTheDocument()

    const nameInput = within(dialog).getByLabelText('Schema name')
    const jsonInput = within(dialog).getByLabelText('Fields (JSON)')
    fireEvent.change(jsonInput, { target: { value: 'not-json' } })
    await user.type(nameInput, 'quality-review')
    await user.click(
      within(dialog).getByRole('button', { name: 'Create evaluation schema' }),
    )
    expect(
      await within(dialog).findByText('Schema fields must be valid JSON.'),
    ).toBeInTheDocument()

    fireEvent.change(jsonInput, {
      target: { value: '{"type":"object","properties":{"accuracy":{"type":"number"}}}' },
    })
    await user.click(
      within(dialog).getByRole('button', { name: 'Create evaluation schema' }),
    )
    expect(
      await within(dialog).findByText(
        "Evaluation schema 'quality-review' already exists.",
      ),
    ).toBeInTheDocument()

    await user.clear(nameInput)
    await user.type(nameInput, 'helpfulness')
    const submitBtn = within(dialog).getByRole('button', {
      name: 'Create evaluation schema',
    })
    await user.click(submitBtn)
    await user.click(submitBtn)
    expect(createCalls).toBe(2)

    resolveCreate(jsonResponse(createdSchema, 201))

    await waitFor(() => {
      expect(window.location.pathname).toBe(
        `/projects/${projectAlpha.id}/evaluations/${createdSchema.id}`,
      )
    })
    expect(await screen.findByRole('heading', { name: 'helpfulness' })).toBeInTheDocument()
  })

  it('displays evaluation details, edits schema, and archives and restores', async () => {
    const user = userEvent.setup()
    let currentSchema = { ...schemaOne }

    setupFetchMock((path, init) => {
      if (path === `/projects/${projectAlpha.id}/evaluation-schemas/${schemaOne.id}`) {
        if (init?.method === 'PATCH') {
          currentSchema = {
            ...currentSchema,
            name: 'quality-review-v3',
            latest_version: 3,
          }
          return jsonResponse(currentSchema)
        }
        if (init?.method === 'DELETE') {
          currentSchema = {
            ...currentSchema,
            archived_at: '2026-02-13T10:00:00Z',
          }
          return jsonResponse({
            status: 'archived',
            project_id: projectAlpha.id,
            schema_id: schemaOne.id,
            archived_at: currentSchema.archived_at,
          })
        }
        return jsonResponse(currentSchema)
      }
      if (
        path === `/projects/${projectAlpha.id}/evaluation-schemas/${schemaOne.id}/restore` &&
        init?.method === 'POST'
      ) {
        currentSchema = { ...currentSchema, archived_at: null }
        return jsonResponse(currentSchema)
      }
      if (path === `/projects/${projectAlpha.id}/evaluation-schemas/${schemaOne.id}`) {
        return jsonResponse(schemaOne)
      }
      return jsonResponse({ detail: 'Not found' }, 404)
    })

    window.history.replaceState(
      {},
      '',
      `/projects/${projectAlpha.id}/evaluations/${schemaOne.id}`,
    )
    render(<App />)

    expect(
      await screen.findByRole('heading', { name: 'quality-review' }),
    ).toBeInTheDocument()
    expect(screen.getByText('accuracy')).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: /Recorded runs/i })).not.toBeInTheDocument()

    // Create new schema version
    await user.click(screen.getByRole('button', { name: 'New version' }))
    const versionDialog = screen.getByRole('dialog', { name: 'New schema version (v3)' })
    await user.click(within(versionDialog).getByRole('button', { name: 'Create v3' }))
    expect(
      await within(versionDialog).findByText(
        'Modify the JSON fields to create a new schema version.',
      ),
    ).toBeInTheDocument()

    const versionJsonInput = within(versionDialog).getByLabelText('Fields (JSON)')
    fireEvent.change(versionJsonInput, {
      target: {
        value:
          '{"type":"object","properties":{"accuracy":{"type":"number","minimum":0,"maximum":1},"clarity":{"type":"number"}}}',
      },
    })
    await user.click(within(versionDialog).getByRole('button', { name: 'Create v3' }))
    expect(await screen.findByText('v3')).toBeInTheDocument()

    // Edit schema
    await user.click(screen.getByRole('button', { name: 'Edit schema' }))
    const editDialog = screen.getByRole('dialog', { name: 'Edit evaluation schema' })
    const editName = within(editDialog).getByLabelText('Schema name')
    await user.clear(editName)
    await user.type(editName, 'quality-review-v3')
    await user.click(within(editDialog).getByRole('button', { name: 'Save changes' }))
    expect(
      await screen.findByRole('heading', { name: 'quality-review-v3' }),
    ).toBeInTheDocument()

    // Archive and restore
    await user.click(screen.getByRole('button', { name: 'Archive schema' }))
    const archiveDialog = screen.getByRole('dialog', { name: 'Archive evaluation schema' })
    await user.click(
      within(archiveDialog).getByRole('button', { name: 'Archive schema' }),
    )
    expect(await screen.findByRole('button', { name: 'Restore schema' })).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Restore schema' }))
    expect(await screen.findByRole('button', { name: 'Edit schema' })).toBeInTheDocument()
  })

  it('prevents stale evaluations from appearing when switching projects', async () => {
    const user = userEvent.setup()

    setupFetchMock((path) => {
      if (
        path ===
        `/projects/${projectAlpha.id}/evaluation-schemas?include_archived=false&limit=50`
      ) {
        return jsonResponse({ items: [schemaOne], next_cursor: null })
      }
      if (
        path ===
        `/projects/${projectBeta.id}/evaluation-schemas?include_archived=false&limit=50`
      ) {
        return jsonResponse({ items: [schemaBeta], next_cursor: null })
      }
      if (path === `/projects/${projectAlpha.id}/evaluation-schemas/${schemaOne.id}`) {
        return jsonResponse(schemaOne)
      }
      return jsonResponse({ detail: 'Not found' }, 404)
    })

    window.history.replaceState({}, '', `/projects/${projectAlpha.id}/evaluations`)
    render(<App />)

    expect(await screen.findByRole('link', { name: 'quality-review' })).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Switch project' }))
    await user.click(screen.getByRole('menuitem', { name: /Billing Summarizer/i }))

    // Navigate to Beta evaluations
    act(() => {
      window.history.pushState({}, '', `/projects/${projectBeta.id}/evaluations`)
      window.dispatchEvent(new PopStateEvent('popstate'))
    })

    expect(
      await screen.findByRole('link', { name: 'invoice-accuracy' }),
    ).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'quality-review' })).not.toBeInTheDocument()
  })
})
