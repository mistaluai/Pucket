import { useEffect, useState } from 'react'
import { AuthProvider, useAuth } from './features/auth/AuthContext'
import { AuthLoadingState, ProtectedRoute } from './features/auth/ProtectedRoute'
import { LoginPage } from './features/auth/LoginPage'
import { SignupPage } from './features/auth/SignupPage'

function useCurrentPath() {
  const [path, setPath] = useState(() => window.location.pathname)

  useEffect(() => {
    const update = () => setPath(window.location.pathname)
    window.addEventListener('popstate', update)
    return () => window.removeEventListener('popstate', update)
  }, [])

  return path
}

function ProtectedHome() {
  const { user, logout } = useAuth()

  return (
    <main className="protected-placeholder">
      <div className="protected-placeholder__content">
        <div className="brand-mark" aria-hidden="true"><span /></div>
        <p className="auth-kicker">Authenticated</p>
        <h1>Welcome back{user?.full_name ? `, ${user.full_name}` : ''}.</h1>
        <p>Your session is active. The application workspace will appear here.</p>
        <button className="secondary-button" type="button" onClick={logout}>Sign out</button>
      </div>
    </main>
  )
}

function RoutedApp() {
  const path = useCurrentPath()
  if (path === '/login') return <LoginPage />
  if (path === '/signup') return <SignupPage />
  return <ProtectedRoute><ProtectedHome /></ProtectedRoute>
}

export default function App() {
  return <AuthProvider><RoutedApp /></AuthProvider>
}
