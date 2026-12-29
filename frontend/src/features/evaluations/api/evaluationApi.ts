import { apiRequest } from '../../../lib/api/client'

export type CursorPaginatedResponse<T> = {
  items: T[]
  next_cursor: string | null
}

export type EvaluationSchema = {
  id: string
  project_id: string
  name: string
  latest_version: number
  fields: Record<string, unknown>
  created_at: string
  updated_at: string
  archived_at: string | null
}

export type CreateEvaluationSchemaPayload = {
  name: string
  fields: Record<string, unknown>
}

export type UpdateEvaluationSchemaPayload = {
  name?: string
  fields?: Record<string, unknown>
}

export type ArchiveEvaluationSchemaResponse = {
  status: 'archived'
  project_id: string
  schema_id: string
  archived_at: string
}

export type RunSource = 'playground' | 'sdk'
export type RunStatus = 'success' | 'error' | 'timeout'

export type PromptRun = {
  id: string
  created_at: string
  project_id: string
  prompt_version_id: string
  experiment_id: string | null
  evaluation_schema_id: string | null
  evaluation_schema_version: number | null
  api_key_id: string | null
  source: RunSource
  status: RunStatus
  error_code: string | null
  model: string
  latency_ms: number
  input_tokens: number
  output_tokens: number
  cost_micros: number
  eval_scores: Record<string, unknown> | null
}

export type RunPayload = {
  run_id: string
  created_at: string
  input_variables: Record<string, unknown>
  raw_output: unknown
}

export type ListEvaluationSchemasParams = {
  includeArchived?: boolean
  cursor?: string | null
  limit?: number
}

export type ListRunsParams = {
  promptName?: string
  promptVersionId?: string
  experimentId?: string
  status?: RunStatus
  source?: RunSource
  model?: string
  evaluationSchemaId?: string
  cursor?: string | null
  limit?: number
}

export const evaluationApi = {
  listSchemas(
    projectId: string,
    params: ListEvaluationSchemasParams,
    token: string,
    signal?: AbortSignal,
  ) {
    const search = new URLSearchParams()
    if (params.includeArchived !== undefined) {
      search.set('include_archived', String(params.includeArchived))
    }
    if (params.cursor) search.set('cursor', params.cursor)
    if (params.limit !== undefined) search.set('limit', String(params.limit))
    const query = search.toString()
    return apiRequest<CursorPaginatedResponse<EvaluationSchema>>(
      `/projects/${projectId}/evaluation-schemas${query ? `?${query}` : ''}`,
      { signal },
      token,
    )
  },

  getSchema(projectId: string, schemaId: string, token: string, signal?: AbortSignal) {
    return apiRequest<EvaluationSchema>(
      `/projects/${projectId}/evaluation-schemas/${schemaId}`,
      { signal },
      token,
    )
  },

  createSchema(
    projectId: string,
    payload: CreateEvaluationSchemaPayload,
    token: string,
  ) {
    return apiRequest<EvaluationSchema>(
      `/projects/${projectId}/evaluation-schemas`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      },
      token,
    )
  },

  updateSchema(
    projectId: string,
    schemaId: string,
    payload: UpdateEvaluationSchemaPayload,
    token: string,
  ) {
    return apiRequest<EvaluationSchema>(
      `/projects/${projectId}/evaluation-schemas/${schemaId}`,
      {
        method: 'PATCH',
        body: JSON.stringify(payload),
      },
      token,
    )
  },

  archiveSchema(projectId: string, schemaId: string, token: string) {
    return apiRequest<ArchiveEvaluationSchemaResponse>(
      `/projects/${projectId}/evaluation-schemas/${schemaId}`,
      {
        method: 'DELETE',
      },
      token,
    )
  },

  restoreSchema(projectId: string, schemaId: string, token: string) {
    return apiRequest<EvaluationSchema>(
      `/projects/${projectId}/evaluation-schemas/${schemaId}/restore`,
      {
        method: 'POST',
      },
      token,
    )
  },

  listRuns(
    projectId: string,
    params: ListRunsParams,
    token: string,
    signal?: AbortSignal,
  ) {
    const search = new URLSearchParams()
    if (params.promptName) search.set('prompt_name', params.promptName)
    if (params.promptVersionId) search.set('prompt_version_id', params.promptVersionId)
    if (params.experimentId) search.set('experiment_id', params.experimentId)
    if (params.status) search.set('status', params.status)
    if (params.source) search.set('source', params.source)
    if (params.model) search.set('model', params.model)
    if (params.evaluationSchemaId) {
      search.set('evaluation_schema_id', params.evaluationSchemaId)
    }
    if (params.cursor) search.set('cursor', params.cursor)
    if (params.limit !== undefined) search.set('limit', String(params.limit))
    const query = search.toString()
    return apiRequest<CursorPaginatedResponse<PromptRun>>(
      `/projects/${projectId}/runs${query ? `?${query}` : ''}`,
      { signal },
      token,
    )
  },

  getRun(projectId: string, runId: string, token: string, signal?: AbortSignal) {
    return apiRequest<PromptRun>(
      `/projects/${projectId}/runs/${runId}`,
      { signal },
      token,
    )
  },

  getRunPayload(projectId: string, runId: string, token: string, signal?: AbortSignal) {
    return apiRequest<RunPayload>(
      `/projects/${projectId}/runs/${runId}/payload`,
      { signal },
      token,
    )
  },
}
