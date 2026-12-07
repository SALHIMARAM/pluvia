import { API_BASE_URL } from './config'

export interface SiteHealth {
  online: boolean
  last_seen: string | null
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function isSiteHealth(value: unknown): value is SiteHealth {
  return (
    isRecord(value) &&
    typeof value.online === 'boolean' &&
    (typeof value.last_seen === 'string' || value.last_seen === null)
  )
}

export async function getSiteHealth(
  siteId: number,
  accessToken: string,
  signal?: AbortSignal,
): Promise<SiteHealth> {
  let response: Response

  try {
    response = await fetch(
      `${API_BASE_URL}/sites/${encodeURIComponent(siteId)}/health`,
      {
        headers: { Authorization: `Bearer ${accessToken}` },
        signal,
      },
    )
  } catch (error) {
    if (error instanceof TypeError) {
      throw new Error(
        'API Pluvia inaccessible. Vérifiez que le backend fonctionne sur le port 8000.',
      )
    }

    throw error
  }

  if (response.status === 401) {
    throw new Error('Session expirée. Veuillez vous reconnecter.')
  }

  if (response.status === 403) {
    throw new Error('Accès refusé : seuls les rôles autorité et admin peuvent consulter la santé.')
  }

  if (response.status === 404) {
    throw new Error('Site ou sonde introuvable.')
  }

  if (!response.ok) {
    throw new Error(`Impossible de charger la santé du site (erreur ${response.status}).`)
  }

  const result: unknown = await response.json()
  if (!isSiteHealth(result)) {
    throw new Error('La réponse de l’API pour la santé du site est invalide.')
  }

  return result
}
