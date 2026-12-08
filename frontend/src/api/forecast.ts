import { API_BASE_URL } from './config'

export type ForecastLabel =
  | 'flood_likely'
  | 'no_flood_expected'
  | 'insufficient_data'

export interface SiteForecast {
  site_id: number
  probability: number | null
  predicted_label: ForecastLabel
  generated_at: string
  horizon_min: number
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function isSiteForecast(value: unknown): value is SiteForecast {
  if (!isRecord(value)) {
    return false
  }

  const probability = value.probability
  return (
    Number.isInteger(value.site_id) &&
    (probability === null ||
      (typeof probability === 'number' &&
        Number.isFinite(probability) &&
        probability >= 0 &&
        probability <= 1)) &&
    (value.predicted_label === 'flood_likely' ||
      value.predicted_label === 'no_flood_expected' ||
      value.predicted_label === 'insufficient_data') &&
    typeof value.generated_at === 'string' &&
    Number.isInteger(value.horizon_min) &&
    Number(value.horizon_min) > 0
  )
}

export async function getSiteForecast(
  siteId: number,
  accessToken: string,
  signal?: AbortSignal,
): Promise<SiteForecast> {
  let response: Response

  try {
    response = await fetch(
      `${API_BASE_URL}/sites/${encodeURIComponent(siteId)}/forecast`,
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
    throw new Error('Accès refusé : seuls les rôles autorité et admin peuvent consulter la prévision.')
  }

  if (response.status === 404) {
    throw new Error('Site introuvable.')
  }

  if (response.status === 503) {
    throw new Error('Le modèle de prévision est indisponible.')
  }

  if (!response.ok) {
    throw new Error(`Impossible de charger la prévision (erreur ${response.status}).`)
  }

  const result: unknown = await response.json()
  if (!isSiteForecast(result)) {
    throw new Error('La réponse de l’API pour la prévision est invalide.')
  }

  return result
}
