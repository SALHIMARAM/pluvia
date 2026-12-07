import { API_BASE_URL } from './config'

export type RiskLevel = 'normal' | 'watch' | 'warning' | 'critical'

export interface SiteStatus {
  site_id: number
  name: string
  lat: number
  lon: number
  h_crit_cm: number | null
  reading_time: string | null
  water_level_cm: number | null
  battery_v: number | null
  reading_confidence: number | null
  risk_level: RiskLevel | null
  risk_confidence: number | null
  rate_of_rise: number | null
  probability: number | null
}

type SiteStatusResponse = Omit<SiteStatus, 'battery_v' | 'reading_confidence'> &
  Partial<Pick<SiteStatus, 'battery_v' | 'reading_confidence'>>

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function isNullableNumber(value: unknown): value is number | null {
  return value === null || (typeof value === 'number' && Number.isFinite(value))
}

function isRiskLevel(value: unknown): value is RiskLevel {
  return (
    value === 'normal' ||
    value === 'watch' ||
    value === 'warning' ||
    value === 'critical'
  )
}

function isSiteStatus(value: unknown): value is SiteStatusResponse {
  if (!isRecord(value)) {
    return false
  }

  return (
    Number.isInteger(value.site_id) &&
    typeof value.name === 'string' &&
    typeof value.lat === 'number' &&
    Number.isFinite(value.lat) &&
    typeof value.lon === 'number' &&
    Number.isFinite(value.lon) &&
    isNullableNumber(value.h_crit_cm) &&
    (typeof value.reading_time === 'string' || value.reading_time === null) &&
    isNullableNumber(value.water_level_cm) &&
    (value.battery_v === undefined || isNullableNumber(value.battery_v)) &&
    (value.reading_confidence === undefined ||
      isNullableNumber(value.reading_confidence)) &&
    (value.risk_level === null || isRiskLevel(value.risk_level)) &&
    isNullableNumber(value.risk_confidence) &&
    isNullableNumber(value.rate_of_rise) &&
    isNullableNumber(value.probability)
  )
}

export async function getSites(): Promise<SiteStatus[]> {
  let response: Response

  try {
    response = await fetch(`${API_BASE_URL}/sites`)
  } catch (error) {
    if (error instanceof TypeError) {
      throw new Error(
        'API Pluvia inaccessible. Vérifiez que le backend fonctionne sur le port 8000.',
      )
    }

    throw error
  }

  if (!response.ok) {
    throw new Error(`Impossible de charger les sites (erreur ${response.status}).`)
  }

  const result: unknown = await response.json()
  if (!Array.isArray(result) || !result.every(isSiteStatus)) {
    throw new Error('La réponse de l’API pour les sites est invalide.')
  }

  return result.map((site) => ({
    ...site,
    battery_v: site.battery_v ?? null,
    reading_confidence: site.reading_confidence ?? null,
  }))
}
