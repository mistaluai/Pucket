export type User = {
  id: string
  email: string
  full_name: string | null
  created_at: string
}

export type LoginResponse = {
  access_token: string
  token_type: string
}
