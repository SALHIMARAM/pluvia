import { API_BASE_URL } from './config'

export interface SiteReading {
  time: string
  device_id: string
  water_distance_cm: number
  water_level_cm: number
  temp_c: number
  battery_v: number
  rain_digital: boolean
  rain_analog: number
  status_flags: number
  confidence: number | null
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function isFiniteNumber(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value)
}

function isSiteReading(value: unknown): value is SiteReading {
  if (!isRecord(value)) {
    return false
  }

  return (
    typeof value.time === 'string' &&
    typeof value.device_id === 'string' &&
    isFiniteNumber(value.water_distance_cm) &&
    isFiniteNumber(value.water_level_cm) &&
    isFiniteNumber(value.temp_c) &&
    isFiniteNumber(value.battery_v) &&
    typeof value.rain_digital === 'boolean' &&
    isFiniteNumber(value.rain_analog) &&
    Number.isInteger(value.status_flags) &&
    (value.confidence === null || isFiniteNumber(value.confidence))
  )
}

export async function getSiteReadings(
  siteId: number,
  accessToken: string,
  signal?: AbortSignal,
): Promise<SiteReading[]> {
  let response: Response

  try {
    response = await fetch(
      `${API_BASE_URL}/sites/${encodeURIComponent(siteId)}/readings?limit=100`,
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
    throw new Error('Accès refusé : seuls les rôles autorité et admin peuvent consulter l’historique.')
  }

  if (response.status === 404) {
    throw new Error('Site introuvable.')
  }

  if (!response.ok) {
    throw new Error(`Impossible de charger l’historique (erreur ${response.status}).`)
  }

  const result: unknown = await response.json()
  if (!Array.isArray(result) || !result.every(isSiteReading)) {
    throw new Error('La réponse de l’API pour l’historique est invalide.')
  }

  return result
}
