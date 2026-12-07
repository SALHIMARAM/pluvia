import { API_BASE_URL } from './config'

export type UserRole = 'citizen' | 'authority' | 'admin'

export interface LoginResponse {
  access_token: string
  token_type: 'bearer'
  role: UserRole
}

function isLoginResponse(value: unknown): value is LoginResponse {
  if (typeof value !== 'object' || value === null) {
    return false
  }

  return (
    'access_token' in value &&
    typeof value.access_token === 'string' &&
    'token_type' in value &&
    value.token_type === 'bearer' &&
    'role' in value &&
    (value.role === 'citizen' ||
      value.role === 'authority' ||
      value.role === 'admin')
  )
}

export async function login(email: string, password: string): Promise<LoginResponse> {
  let response: Response

  try {
    response = await fetch(`${API_BASE_URL}/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, password }),
    })
  } catch (error) {
    if (error instanceof TypeError) {
      throw new Error(
        'API Pluvia inaccessible. Vérifiez que le backend fonctionne sur le port 8000.',
      )
    }

    throw error
  }

  if (response.status === 429) {
    const retryAfter = Number(response.headers.get('Retry-After'))
    const delay = Number.isFinite(retryAfter) && retryAfter > 0
      ? ` Réessayez dans ${retryAfter} seconde(s).`
      : ''
    throw new Error(`Trop de tentatives de connexion.${delay}`)
  }

  if (response.status === 401) {
    throw new Error('Adresse e-mail ou mot de passe incorrect.')
  }

  if (!response.ok) {
    throw new Error(`Connexion impossible (erreur ${response.status}).`)
  }

  const result: unknown = await response.json()
  if (!isLoginResponse(result)) {
    throw new Error('La réponse de connexion du serveur est invalide.')
  }

  return result
}
