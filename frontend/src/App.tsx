import { useEffect, useState } from 'react'
import { AuthProvider } from './features/auth/AuthContext'
import { AuthLoadingState, ProtectedRoute } from './features/auth/ProtectedRoute'
import { LoginPage } from './features/auth/LoginPage'
import { SignupPage } from './features/auth/SignupPage'
import { ApplicationShell } from './features/shell/ApplicationShell'

function useCurrentPath() {
  const [path, setPath] = useState(() => window.location.pathname)
  useEffect(() => { const update = () => setPath(window.location.pathname); window.addEventListener('popstate', update); return () => window.removeEventListener('popstate', update) }, [])
  return path
}

function RoutedApp() {
  const path = useCurrentPath()
  useEffect(() => {
    if (path === '/login') document.title = 'Sign in — Pucket'
    else if (path === '/signup') document.title = 'Sign up — Pucket'
  }, [path])
  if (path === '/login') return <LoginPage />
  if (path === '/signup') return <SignupPage />
  return <ProtectedRoute><ApplicationShell path={path} /></ProtectedRoute>
}

export default function App() {
  return <AuthProvider><RoutedApp /></AuthProvider>
}
