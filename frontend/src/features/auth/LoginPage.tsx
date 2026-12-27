import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { ApiError } from '../../lib/api/client'
import { useAuth } from './AuthContext'

const emailPattern = /^[^@\s]+@[^@\s]+\.[^@\s]+$/

function getRedirectTarget(): string {
  const target = new URLSearchParams(window.location.search).get('redirect')
  return target?.startsWith('/') && !target.startsWith('//') ? target : '/'
}

function navigate(path: string): void {
  window.history.replaceState({}, '', path)
  window.dispatchEvent(new PopStateEvent('popstate'))
}

function getSignupPath(): string {
  const redirect = new URLSearchParams(window.location.search).get('redirect')
  return redirect ? `/signup?redirect=${encodeURIComponent(redirect)}` : '/signup'
}

export function LoginPage() {
  const { status, login } = useAuth()
  const emailRef = useRef<HTMLInputElement>(null)
  const passwordRef = useRef<HTMLInputElement>(null)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [fieldErrors, setFieldErrors] = useState<{ email?: string; password?: string }>({})
  const [submitError, setSubmitError] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)
  const registered = new URLSearchParams(window.location.search).get('registered') === '1'

  useEffect(() => {
    if (status === 'authenticated') navigate(getRedirectTarget())
  }, [status])

  function validate() {
    const errors: { email?: string; password?: string } = {}
    if (!email.trim()) errors.email = 'Enter your email address.'
    else if (!emailPattern.test(email.trim())) errors.email = 'Enter a valid email address.'
    if (!password) errors.password = 'Enter your password.'
    else if (password.length < 8) errors.password = 'Password must be at least 8 characters.'
    setFieldErrors(errors)
    return errors
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setSubmitError('')
    const errors = validate()
    if (Object.keys(errors).length) {
      if (errors.email) emailRef.current?.focus()
      else passwordRef.current?.focus()
      return
    }

    setIsSubmitting(true)
    try {
      await login(email.trim(), password)
    } catch (error) {
      if (error instanceof ApiError && (error.status === 401 || error.status === 422)) {
        setSubmitError('That email or password is not correct. Check your details and try again.')
      } else if (error instanceof ApiError) {
        setSubmitError(error.message)
      } else {
        setSubmitError('Sign in failed. Check your connection and try again.')
      }
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <main className="auth-page">
      <section className="auth-panel" aria-labelledby="login-title">
        <div className="auth-brand">
          <div className="brand-mark" aria-hidden="true"><span /></div>
          <span translate="no">Pucket</span>
        </div>

        <div className="auth-heading">
          <p className="auth-kicker">Prompt workspace</p>
          <h1 id="login-title">Sign in to Pucket</h1>
          <p>Keep your prompts precise, reviewable, and ready to ship.</p>
        </div>

        <form className="auth-form" onSubmit={handleSubmit} noValidate>
          <div className="field-group">
            <label htmlFor="email">Email address</label>
            <input
              ref={emailRef}
              id="email"
              name="email"
              type="email"
              inputMode="email"
              autoComplete="email"
              spellCheck={false}
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              aria-invalid={Boolean(fieldErrors.email)}
              aria-describedby={fieldErrors.email ? 'email-error' : undefined}
              placeholder="you@company.com"
              disabled={isSubmitting}
            />
            {fieldErrors.email && <p id="email-error" className="field-error">{fieldErrors.email}</p>}
          </div>

          <div className="field-group">
            <label htmlFor="password">Password</label>
            <div className="password-field">
              <input
                ref={passwordRef}
                id="password"
                name="password"
                type={showPassword ? 'text' : 'password'}
                autoComplete="current-password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                aria-invalid={Boolean(fieldErrors.password)}
                aria-describedby={fieldErrors.password ? 'password-error' : undefined}
                disabled={isSubmitting}
              />
              <button
                type="button"
                className="password-toggle"
                onClick={() => setShowPassword((visible) => !visible)}
                aria-label={showPassword ? 'Hide password' : 'Show password'}
                disabled={isSubmitting}
              >
                {showPassword ? 'Hide' : 'Show'}
              </button>
            </div>
            {fieldErrors.password && <p id="password-error" className="field-error">{fieldErrors.password}</p>}
          </div>

          {submitError && <p className="form-error" role="alert">{submitError}</p>}

          <button className="primary-button" type="submit" disabled={isSubmitting}>
            {isSubmitting ? 'Signing in…' : 'Sign in'}
          </button>
        </form>

        {registered && <p className="form-success" role="status">Account created. Sign in to continue.</p>}
        <p className="auth-switch">New to Pucket? <a className="auth-link" href={getSignupPath()}>Create an account</a></p>
      </section>
    </main>
  )
}
