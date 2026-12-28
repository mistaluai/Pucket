import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { ApiError } from '../../lib/api/client'
import { useAuth } from '../auth/AuthContext'
import { readSessionToken } from '../auth/sessionStorage'
import { projectApi } from './api/projectApi'
import type { CreateProjectPayload, Project, UpdateProjectPayload } from './api/projectApi'

type ProjectsStateValue = {
  projects: Project[]
  isLoading: boolean
  error: string | null
  activeProject: Project | null
}

type ProjectsActionsValue = {
  refreshProjects: () => Promise<void>
  createProject: (payload: CreateProjectPayload) => Promise<Project>
  updateProject: (projectId: string, payload: UpdateProjectPayload) => Promise<Project>
  deleteProject: (projectId: string) => Promise<void>
}

const ProjectsStateContext = createContext<ProjectsStateValue | null>(null)
const ProjectsActionsContext = createContext<ProjectsActionsValue | null>(null)

export function ProjectsProvider({
  activeProjectId,
  children,
}: {
  activeProjectId: string | null
  children: ReactNode
}) {
  const { logout } = useAuth()
  const [projects, setProjects] = useState<Project[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const handleApiError = useCallback(
    (err: unknown, fallbackMessage: string): string => {
      if (err instanceof ApiError) {
        if (err.status === 401) {
          logout()
        }
        return err.message
      }
      return fallbackMessage
    },
    [logout],
  )

  const fetchProjects = useCallback(
    async (signal?: AbortSignal) => {
      const token = readSessionToken()
      if (!token) {
        setProjects([])
        setIsLoading(false)
        return
      }
      setIsLoading(true)
      setError(null)
      try {
        const response = await projectApi.list(token, signal)
        setProjects(response.items)
      } catch (err: unknown) {
        if (err instanceof DOMException && err.name === 'AbortError') return
        setError(handleApiError(err, 'Projects could not be loaded.'))
      } finally {
        if (!signal?.aborted) {
          setIsLoading(false)
        }
      }
    },
    [handleApiError],
  )

  useEffect(() => {
    const controller = new AbortController()
    void fetchProjects(controller.signal)
    return () => controller.abort()
  }, [fetchProjects])

  const refreshProjects = useCallback(async () => {
    await fetchProjects()
  }, [fetchProjects])

  const createProject = useCallback(
    async (payload: CreateProjectPayload): Promise<Project> => {
      const token = readSessionToken()
      if (!token) {
        logout()
        throw new ApiError('Your session has expired. Sign in again.', 401)
      }
      try {
        const created = await projectApi.create(payload, token)
        setProjects((prev) => [created, ...prev])
        return created
      } catch (err: unknown) {
        if (err instanceof ApiError && err.status === 401) logout()
        throw err
      }
    },
    [logout],
  )

  const updateProject = useCallback(
    async (projectId: string, payload: UpdateProjectPayload): Promise<Project> => {
      const token = readSessionToken()
      if (!token) {
        logout()
        throw new ApiError('Your session has expired. Sign in again.', 401)
      }
      try {
        const updated = await projectApi.update(projectId, payload, token)
        setProjects((prev) => prev.map((item) => (item.id === projectId ? updated : item)))
        return updated
      } catch (err: unknown) {
        if (err instanceof ApiError && err.status === 401) logout()
        throw err
      }
    },
    [logout],
  )

  const deleteProject = useCallback(
    async (projectId: string): Promise<void> => {
      const token = readSessionToken()
      if (!token) {
        logout()
        throw new ApiError('Your session has expired. Sign in again.', 401)
      }
      try {
        await projectApi.remove(projectId, token)
        setProjects((prev) => prev.filter((item) => item.id !== projectId))
      } catch (err: unknown) {
        if (err instanceof ApiError && err.status === 401) logout()
        throw err
      }
    },
    [logout],
  )

  const activeProject = useMemo(() => {
    if (!activeProjectId) return null
    return projects.find((item) => item.id === activeProjectId) ?? null
  }, [projects, activeProjectId])

  const stateValue = useMemo<ProjectsStateValue>(
    () => ({
      projects,
      isLoading,
      error,
      activeProject,
    }),
    [projects, isLoading, error, activeProject],
  )

  const actionsValue = useMemo<ProjectsActionsValue>(
    () => ({
      refreshProjects,
      createProject,
      updateProject,
      deleteProject,
    }),
    [refreshProjects, createProject, updateProject, deleteProject],
  )

  return (
    <ProjectsActionsContext.Provider value={actionsValue}>
      <ProjectsStateContext.Provider value={stateValue}>{children}</ProjectsStateContext.Provider>
    </ProjectsActionsContext.Provider>
  )
}

export function useProjectsState(): ProjectsStateValue {
  const context = useContext(ProjectsStateContext)
  if (!context) throw new Error('useProjectsState must be used within ProjectsProvider')
  return context
}

export function useProjectsActions(): ProjectsActionsValue {
  const context = useContext(ProjectsActionsContext)
  if (!context) throw new Error('useProjectsActions must be used within ProjectsProvider')
  return context
}

export function useProjects(): ProjectsStateValue & ProjectsActionsValue {
  return {
    ...useProjectsState(),
    ...useProjectsActions(),
  }
}
