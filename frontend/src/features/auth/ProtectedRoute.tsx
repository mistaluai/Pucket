import { useEffect } from 'react'
import type { ReactNode } from 'react'
import { useAuth } from './AuthContext'

function navigate(path: string, replace = false): void {
  window.history[replace ? 'replaceState' : 'pushState']({}, '', path)
  window.dispatchEvent(new PopStateEvent('popstate'))
}

export function ProtectedRoute({ children }: { children: ReactNode }) {
  const { status } = useAuth()

  useEffect(() => {
    if (status === 'unauthenticated') {
      const requestedPath = `${window.location.pathname}${window.location.search}${window.location.hash}`
      navigate(`/login?redirect=${encodeURIComponent(requestedPath)}`, true)
    }
  }, [status])

  if (status === 'loading') return <AuthLoadingState label="Checking your session…" />
  if (status === 'unauthenticated') return <AuthLoadingState label="Taking you to sign in…" />
  return <>{children}</>
}

export function AuthLoadingState({ label }: { label: string }) {
  return (
    <main className="auth-loading" aria-live="polite" aria-busy="true">
      <div className="brand-mark" aria-hidden="true"><span /></div>
      <p>{label}</p>
    </main>
  )
}
