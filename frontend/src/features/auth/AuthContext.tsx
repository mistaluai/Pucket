import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { ApiError } from '../../lib/api/client'
import { authApi } from './api/authApi'
import type { User } from './api/types'
import { clearSessionToken, readSessionToken, writeSessionToken } from './sessionStorage'

type AuthStatus = 'loading' | 'authenticated' | 'unauthenticated'

type AuthContextValue = {
  status: AuthStatus
  user: User | null
  login: (email: string, password: string) => Promise<void>
  logout: () => void
}

const AuthContext = createContext<AuthContextValue | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<AuthStatus>('loading')
  const [user, setUser] = useState<User | null>(null)

  useEffect(() => {
    const token = readSessionToken()
    if (!token) {
      setStatus('unauthenticated')
      return
    }

    authApi.me(token).then(
      (nextUser) => {
        setUser(nextUser)
        setStatus('authenticated')
      },
      (error: unknown) => {
        if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
          clearSessionToken()
        }
        setUser(null)
        setStatus('unauthenticated')
      },
    )
  }, [])

  const login = useCallback(async (email: string, password: string) => {
    const response = await authApi.login(email, password)
    writeSessionToken(response.access_token)
    try {
      const nextUser = await authApi.me(response.access_token)
      setUser(nextUser)
      setStatus('authenticated')
    } catch (error) {
      clearSessionToken()
      setUser(null)
      setStatus('unauthenticated')
      throw error
    }
  }, [])

  const logout = useCallback(() => {
    // The backend exposes no logout endpoint. Clearing the bearer token prevents
    // further frontend access; the server session expires according to its TTL.
    clearSessionToken()
    setUser(null)
    setStatus('unauthenticated')
  }, [])

  const value = useMemo(() => ({ status, user, login, logout }), [status, user, login, logout])

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext)
  if (!context) throw new Error('useAuth must be used within AuthProvider')
  return context
}
