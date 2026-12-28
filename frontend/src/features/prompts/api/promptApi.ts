import { apiRequest } from '../../../lib/api/client'

export type PaginationMeta = {
  page: number
  page_size: number
  total_items: number
  total_pages: number
}

export type PaginatedResponse<T> = {
  items: T[]
  pagination: PaginationMeta
}

export type PromptSummary = {
  project_id: string
  name: string
  archived: boolean
  latest_version: number
  labels: Record<string, number>
  created_at: string
  updated_at: string
}

export type PromptVersionSnapshot = {
  version: number
  template: string
  config: Record<string, unknown>
  created_at: string
}

export type PromptDetail = {
  project_id: string
  name: string
  archived: boolean
  created_at: string
  updated_at: string
  labels: Record<string, number>
  versions: PromptVersionSnapshot[]
}

export type CreatePromptPayload = {
  name: string
  template: string
  config?: Record<string, unknown>
  labels?: string[]
}

export type ArchivePromptResponse = {
  status: string
  project_id: string
  prompt_name: string
  archived_at: string
}

export type AssignPromptLabelPayload = {
  version_number: number
}

export type AssignPromptLabelResponse = {
  status: 'assigned' | 'updated'
  project_id: string
  prompt_name: string
  label_value: string
  version_number: number
}

export type DeletePromptLabelResponse = {
  status: 'deleted'
  project_id: string
  prompt_name: string
  label_value: string
}

export type ActorType = 'user' | 'api_key' | 'agent' | 'worker'

export type PromptVersionSummary = {
  id: string
  version_number: number
  change_summary: string | null
  created_by: string | null
  created_at: string
  created_by_type: ActorType | null
}

export type PromptVersionDetail = {
  id: string
  prompt_name: string
  version_number: number
  template: string
  created_at: string
  config: Record<string, unknown>
  change_summary: string | null
  created_by: string | null
  created_by_type: ActorType | null
}

export type CreatePromptVersionPayload = {
  template: string
  config?: Record<string, unknown>
  change_summary?: string | null
}

export type ComparedVersionInfo = {
  ref: string
  resolved_by: 'version' | 'label' | 'latest'
  version_number: number
  template: string
  config: Record<string, unknown>
  change_summary: string | null
  created_by: string | null
  created_at: string
  created_by_type: ActorType | null
}

export type TemplateDiffLine = {
  type: 'unchanged' | 'added' | 'removed'
  content: string
  base_line: number | null
  target_line: number | null
}

export type TemplateDiff = {
  has_changes: boolean
  whitespace_only_changes: boolean
  unified_diff: string
  lines: TemplateDiffLine[]
  added_lines: number
  removed_lines: number
  unchanged_lines: number
}

export type ConfigFieldChange = {
  base: unknown
  target: unknown
}

export type ConfigDiff = {
  has_changes: boolean
  added: Record<string, unknown>
  removed: Record<string, unknown>
  changed: Record<string, ConfigFieldChange>
}

export type PromptComparisonResponse = {
  project_id: string
  prompt_name: string
  has_changes: boolean
  base: ComparedVersionInfo
  target: ComparedVersionInfo
  template_diff: TemplateDiff
  config_diff: ConfigDiff
}

export type ListPromptsParams = {
  page?: number
  pageSize?: number
  includeArchived?: boolean
}

export const promptApi = {
  list(projectId: string, params: ListPromptsParams, token: string, signal?: AbortSignal) {
    const search = new URLSearchParams()
    if (params.page !== undefined) search.set('page', String(params.page))
    if (params.pageSize !== undefined) search.set('page_size', String(params.pageSize))
    if (params.includeArchived !== undefined) {
      search.set('include_archived', String(params.includeArchived))
    }
    const query = search.toString()
    const path = `/projects/${projectId}/prompts${query ? `?${query}` : ''}`
    return apiRequest<PaginatedResponse<PromptSummary>>(path, { signal }, token)
  },

  create(projectId: string, payload: CreatePromptPayload, token: string) {
    return apiRequest<PromptDetail>(
      `/projects/${projectId}/prompts`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      },
      token,
    )
  },

  archive(projectId: string, promptName: string, token: string) {
    return apiRequest<ArchivePromptResponse>(
      `/projects/${projectId}/prompts/${encodeURIComponent(promptName)}`,
      {
        method: 'DELETE',
      },
      token,
    )
  },

  assignLabel(
    projectId: string,
    promptName: string,
    labelValue: string,
    payload: AssignPromptLabelPayload,
    token: string,
  ) {
    return apiRequest<AssignPromptLabelResponse>(
      `/projects/${projectId}/prompts/${encodeURIComponent(promptName)}/labels/${encodeURIComponent(labelValue)}`,
      {
        method: 'PUT',
        body: JSON.stringify(payload),
      },
      token,
    )
  },

  deleteLabel(projectId: string, promptName: string, labelValue: string, token: string) {
    return apiRequest<DeletePromptLabelResponse>(
      `/projects/${projectId}/prompts/${encodeURIComponent(promptName)}/labels/${encodeURIComponent(labelValue)}`,
      {
        method: 'DELETE',
      },
      token,
    )
  },

  listVersions(
    projectId: string,
    promptName: string,
    params: { page?: number; pageSize?: number },
    token: string,
    signal?: AbortSignal,
  ) {
    const search = new URLSearchParams()
    if (params.page !== undefined) search.set('page', String(params.page))
    if (params.pageSize !== undefined) search.set('page_size', String(params.pageSize))
    const query = search.toString()
    return apiRequest<PaginatedResponse<PromptVersionSummary>>(
      `/projects/${projectId}/prompts/${encodeURIComponent(promptName)}/versions${query ? `?${query}` : ''}`,
      { signal },
      token,
    )
  },

  getVersion(
    projectId: string,
    promptName: string,
    versionNumber: number,
    token: string,
    signal?: AbortSignal,
  ) {
    return apiRequest<PromptVersionDetail>(
      `/projects/${projectId}/prompts/${encodeURIComponent(promptName)}/versions/${versionNumber}`,
      { signal },
      token,
    )
  },

  createVersion(
    projectId: string,
    promptName: string,
    payload: CreatePromptVersionPayload,
    token: string,
  ) {
    return apiRequest<PromptVersionDetail>(
      `/projects/${projectId}/prompts/${encodeURIComponent(promptName)}/versions`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      },
      token,
    )
  },

  compareVersions(
    projectId: string,
    promptName: string,
    base: string,
    target: string,
    token: string,
    signal?: AbortSignal,
  ) {
    const search = new URLSearchParams({ base, target })
    return apiRequest<PromptComparisonResponse>(
      `/projects/${projectId}/prompts/${encodeURIComponent(promptName)}/versions/compare?${search.toString()}`,
      { signal },
      token,
    )
  },
}
