import { apiRequest } from '../../../lib/api/client'

export type ProjectRole = 'owner' | 'collaborator'

export type Project = {
  id: string
  name: string
  description: string | null
  owner_id: string
  role: ProjectRole
  created_at: string
  updated_at: string
}

export type ProjectMember = {
  user_id: string
  email: string
  full_name: string | null
  role: ProjectRole
  joined_at: string
}

export type CreateProjectPayload = {
  name: string
  description?: string | null
}

export type UpdateProjectPayload = {
  name?: string
  description?: string | null
}

export type DeleteProjectResponse = {
  status: 'deleted'
  project_id: string
}

export type AddProjectMemberPayload = {
  email: string
}

export type RemoveProjectMemberResponse = {
  status: 'removed'
  user_id: string
}

export type ListResponse<T> = {
  items: T[]
}

export const projectApi = {
  list(token: string, signal?: AbortSignal) {
    return apiRequest<ListResponse<Project>>('/projects', { signal }, token)
  },

  get(projectId: string, token: string, signal?: AbortSignal) {
    return apiRequest<Project>(`/projects/${projectId}`, { signal }, token)
  },

  create(payload: CreateProjectPayload, token: string) {
    return apiRequest<Project>(
      '/projects',
      {
        method: 'POST',
        body: JSON.stringify(payload),
      },
      token,
    )
  },

  update(projectId: string, payload: UpdateProjectPayload, token: string) {
    return apiRequest<Project>(
      `/projects/${projectId}`,
      {
        method: 'PATCH',
        body: JSON.stringify(payload),
      },
      token,
    )
  },

  remove(projectId: string, token: string) {
    return apiRequest<DeleteProjectResponse>(
      `/projects/${projectId}`,
      {
        method: 'DELETE',
      },
      token,
    )
  },

  listMembers(projectId: string, token: string, signal?: AbortSignal) {
    return apiRequest<ListResponse<ProjectMember>>(
      `/projects/${projectId}/members`,
      { signal },
      token,
    )
  },

  addMember(projectId: string, payload: AddProjectMemberPayload, token: string) {
    return apiRequest<ProjectMember>(
      `/projects/${projectId}/members`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      },
      token,
    )
  },

  removeMember(projectId: string, userId: string, token: string) {
    return apiRequest<RemoveProjectMemberResponse>(
      `/projects/${projectId}/members/${userId}`,
      {
        method: 'DELETE',
      },
      token,
    )
  },
}
