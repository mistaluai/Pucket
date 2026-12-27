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

type ListResponse<T> = { items: T[]; total: number }

export const projectApi = {
  list(token: string, signal?: AbortSignal) {
    return apiRequest<ListResponse<Project>>('/projects', { signal }, token)
  },
}
