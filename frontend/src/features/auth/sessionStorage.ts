export const SESSION_STORAGE_KEY = 'pucket.auth.session.v1'

export function readSessionToken(): string | null {
  try {
    return sessionStorage.getItem(SESSION_STORAGE_KEY)
  } catch {
    return null
  }
}

export function writeSessionToken(token: string): void {
  sessionStorage.setItem(SESSION_STORAGE_KEY, token)
}

export function clearSessionToken(): void {
  sessionStorage.removeItem(SESSION_STORAGE_KEY)
}
