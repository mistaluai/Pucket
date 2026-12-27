import { apiRequest } from '../../../lib/api/client'
import type { LoginResponse, User } from './types'

export const authApi = {
  login(email: string, password: string) {
    return apiRequest<LoginResponse>('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    })
  },

  register(email: string, password: string, fullName?: string) {
    return apiRequest<User>('/auth/register', {
      method: 'POST',
      body: JSON.stringify({
        email,
        password,
        ...(fullName ? { full_name: fullName } : {}),
      }),
    })
  },

  me(token: string) {
    return apiRequest<User>('/auth/me', {}, token)
  },
}
