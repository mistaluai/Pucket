import { useEffect, useRef, useState } from 'react'
import type { FormEvent, RefObject } from 'react'
import { ApiError } from '../../lib/api/client'
import { authApi } from './api/authApi'
import { useAuth } from './AuthContext'

const emailPattern = /^[^@\s]+@[^@\s]+\.[^@\s]+$/

function getRedirectTarget(): string {
  const target = new URLSearchParams(window.location.search).get('redirect')
  return target?.startsWith('/') && !target.startsWith('//') ? target : '/'
}

function getLoginPath(): string {
  const redirect = new URLSearchParams(window.location.search).get('redirect')
  return redirect
    ? `/login?registered=1&redirect=${encodeURIComponent(getRedirectTarget())}`
    : '/login?registered=1'
}

function navigate(path: string): void {
  window.history.replaceState({}, '', path)
  window.dispatchEvent(new PopStateEvent('popstate'))
}

export function SignupPage() {
  const { status } = useAuth()
  const nameRef = useRef<HTMLInputElement>(null)
  const emailRef = useRef<HTMLInputElement>(null)
  const passwordRef = useRef<HTMLInputElement>(null)
  const [fullName, setFullName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [showConfirmPassword, setShowConfirmPassword] = useState(false)
  const [fieldErrors, setFieldErrors] = useState<{
    email?: string
    password?: string
    confirmPassword?: string
  }>({})
  const [submitError, setSubmitError] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [isCreated, setIsCreated] = useState(false)

  useEffect(() => {
    if (status === 'authenticated') navigate(getRedirectTarget())
  }, [status])

  function validate() {
    const errors: typeof fieldErrors = {}
    if (!email.trim()) errors.email = 'Enter your email address.'
    else if (!emailPattern.test(email.trim())) errors.email = 'Enter a valid email address.'
    if (!password) errors.password = 'Create a password.'
    else if (password.length < 8) errors.password = 'Password must be at least 8 characters.'
    else if (password.length > 128) errors.password = 'Password must be 128 characters or fewer.'
    if (!confirmPassword) errors.confirmPassword = 'Confirm your password.'
    else if (password !== confirmPassword) errors.confirmPassword = 'Passwords do not match.'
    setFieldErrors(errors)
    return errors
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setSubmitError('')
    const errors = validate()
    if (Object.keys(errors).length) {
      if (errors.email) emailRef.current?.focus()
      else if (errors.password) passwordRef.current?.focus()
      return
    }

    setIsSubmitting(true)
    try {
      await authApi.register(email.trim(), password, fullName.trim() || undefined)
      setIsCreated(true)
    } catch (error) {
      if (error instanceof ApiError && error.status === 409) {
        setSubmitError('An account with this email already exists. Use a different email or sign in.')
      } else if (error instanceof ApiError && error.status === 422) {
        setSubmitError('Check your details and try again.')
      } else if (error instanceof ApiError) {
        setSubmitError(error.message)
      } else {
        setSubmitError('Account creation failed. Check your connection and try again.')
      }
    } finally {
      setIsSubmitting(false)
    }
  }

  if (isCreated) {
    return (
      <main className="auth-page">
        <section className="auth-panel" aria-labelledby="signup-success-title">
          <div className="auth-brand">
            <div className="brand-mark" aria-hidden="true"><span /></div>
            <span translate="no">Pucket</span>
          </div>
          <div className="auth-heading">
            <p className="auth-kicker">Account created</p>
            <h1 id="signup-success-title">Your workspace is ready</h1>
            <p>Sign in with your new credentials to continue.</p>
          </div>
          <button className="primary-button auth-success-action" type="button" onClick={() => navigate(getLoginPath())}>
            Sign in
          </button>
        </section>
      </main>
    )
  }

  return (
    <main className="auth-page">
      <section className="auth-panel" aria-labelledby="signup-title">
        <div className="auth-brand">
          <div className="brand-mark" aria-hidden="true"><span /></div>
          <span translate="no">Pucket</span>
        </div>

        <div className="auth-heading">
          <p className="auth-kicker">Prompt workspace</p>
          <h1 id="signup-title">Create your Pucket account</h1>
          <p>Start building a clear history for every prompt change.</p>
        </div>

        <form className="auth-form" onSubmit={handleSubmit} noValidate>
          <div className="field-group">
            <label htmlFor="full-name">Full name <span className="optional-label">Optional</span></label>
            <input
              ref={nameRef}
              id="full-name"
              name="full_name"
              type="text"
              autoComplete="name"
              value={fullName}
              onChange={(event) => setFullName(event.target.value)}
              placeholder="Ada Lovelace"
              disabled={isSubmitting}
            />
          </div>

          <div className="field-group">
            <label htmlFor="signup-email">Email address</label>
            <input
              ref={emailRef}
              id="signup-email"
              name="email"
              type="email"
              inputMode="email"
              autoComplete="email"
              spellCheck={false}
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              aria-invalid={Boolean(fieldErrors.email)}
              aria-describedby={fieldErrors.email ? 'signup-email-error' : undefined}
              placeholder="you@company.com"
              disabled={isSubmitting}
            />
            {fieldErrors.email && <p id="signup-email-error" className="field-error">{fieldErrors.email}</p>}
          </div>

          <PasswordField
            id="signup-password"
            label="Password"
            value={password}
            visible={showPassword}
            error={fieldErrors.password}
            inputRef={passwordRef}
            onChange={setPassword}
            onToggle={() => setShowPassword((visible) => !visible)}
            disabled={isSubmitting}
          />

          <PasswordField
            id="confirm-password"
            label="Confirm password"
            value={confirmPassword}
            visible={showConfirmPassword}
            error={fieldErrors.confirmPassword}
            onChange={setConfirmPassword}
            onToggle={() => setShowConfirmPassword((visible) => !visible)}
            disabled={isSubmitting}
          />

          {submitError && <p className="form-error" role="alert">{submitError}</p>}

          <button className="primary-button" type="submit" disabled={isSubmitting}>
            {isSubmitting ? 'Creating account…' : 'Create account'}
          </button>
        </form>

        <p className="auth-switch">Already have an account? <a className="auth-link" href={getLoginPath()}>Sign in</a></p>
      </section>
    </main>
  )
}

type PasswordFieldProps = {
  id: string
  label: string
  value: string
  visible: boolean
  error?: string
  inputRef?: RefObject<HTMLInputElement | null>
  onChange: (value: string) => void
  onToggle: () => void
  disabled: boolean
}

function PasswordField({ id, label, value, visible, error, inputRef, onChange, onToggle, disabled }: PasswordFieldProps) {
  const errorId = `${id}-error`
  return (
    <div className="field-group">
      <label htmlFor={id}>{label}</label>
      <div className="password-field">
        <input
          ref={inputRef}
          id={id}
          name={id}
          type={visible ? 'text' : 'password'}
          autoComplete="new-password"
          value={value}
          onChange={(event) => onChange(event.target.value)}
          aria-invalid={Boolean(error)}
          aria-describedby={error ? errorId : undefined}
          disabled={disabled}
        />
        <button
          type="button"
          className="password-toggle"
          onClick={onToggle}
          aria-label={visible ? `Hide ${label.toLowerCase()}` : `Show ${label.toLowerCase()}`}
          disabled={disabled}
        >
          {visible ? 'Hide' : 'Show'}
        </button>
      </div>
      {error && <p id={errorId} className="field-error">{error}</p>}
    </div>
  )
}
