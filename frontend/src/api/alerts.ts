import { API_BASE_URL } from './config'
import type { RiskLevel } from './sites'

export type AlertStatus = 'pending' | 'acknowledged' | 'sent' | 'dismissed'
export type ReleaseReason = 'acknowledged' | 'auto_timeout'

export interface SiteAlert {
  id: number
  site_id: number
  level: RiskLevel
  message: string
  recommended_action: string | null
  status: AlertStatus
  created_at: string
  acknowledged_by: number | string | null
  acknowledged_at: string | null
  sms_sent_at: string | null
  confidence?: number | null
  needs_verification?: boolean
  release_reason?: ReleaseReason | null
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function isAlertStatus(value: unknown): value is AlertStatus {
  return (
    value === 'pending' ||
    value === 'acknowledged' ||
    value === 'sent' ||
    value === 'dismissed'
  )
}

function isRiskLevel(value: unknown): value is RiskLevel {
  return (
    value === 'normal' ||
    value === 'watch' ||
    value === 'warning' ||
    value === 'critical'
  )
}

function isNullableString(value: unknown): value is string | null {
  return value === null || typeof value === 'string'
}

function isAlert(value: unknown): value is SiteAlert {
  if (!isRecord(value)) {
    return false
  }

  const optionalConfidence =
    value.confidence === undefined ||
    value.confidence === null ||
    (typeof value.confidence === 'number' && Number.isFinite(value.confidence))
  const optionalVerification =
    value.needs_verification === undefined ||
    typeof value.needs_verification === 'boolean'
  const optionalReleaseReason =
    value.release_reason === undefined ||
    value.release_reason === null ||
    value.release_reason === 'acknowledged' ||
    value.release_reason === 'auto_timeout'

  return (
    Number.isInteger(value.id) &&
    Number.isInteger(value.site_id) &&
    isRiskLevel(value.level) &&
    typeof value.message === 'string' &&
    isNullableString(value.recommended_action) &&
    isAlertStatus(value.status) &&
    typeof value.created_at === 'string' &&
    (typeof value.acknowledged_by === 'number' ||
      typeof value.acknowledged_by === 'string' ||
      value.acknowledged_by === null) &&
    isNullableString(value.acknowledged_at) &&
    isNullableString(value.sms_sent_at) &&
    optionalConfidence &&
    optionalVerification &&
    optionalReleaseReason
  )
}

export async function getAlerts(
  accessToken: string,
  status?: AlertStatus,
  signal?: AbortSignal,
): Promise<SiteAlert[]> {
  const query = new URLSearchParams({ limit: '50', offset: '0' })
  if (status) {
    query.set('status', status)
  }

  let response: Response
  try {
    response = await fetch(`${API_BASE_URL}/alerts?${query}`, {
      headers: { Authorization: `Bearer ${accessToken}` },
      signal,
    })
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
    throw new Error('Accès refusé par l’API pour ce rôle.')
  }

  if (!response.ok) {
    throw new Error(`Impossible de charger les alertes (erreur ${response.status}).`)
  }

  const result: unknown = await response.json()
  if (!Array.isArray(result) || !result.every(isAlert)) {
    throw new Error('La réponse de l’API pour les alertes est invalide.')
  }

  return result
}

export async function acknowledgeAlert(
  alertId: number,
  accessToken: string,
): Promise<void> {
  let response: Response
  try {
    response = await fetch(
      `${API_BASE_URL}/alerts/${encodeURIComponent(alertId)}/ack`,
      {
        method: 'POST',
        headers: { Authorization: `Bearer ${accessToken}` },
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
    throw new Error('Accès refusé par l’API pour ce rôle.')
  }

  if (response.status === 404) {
    throw new Error('Cette alerte est introuvable.')
  }

  if (response.status === 409) {
    throw new Error('Cette alerte n’est plus en attente ou a déjà été acquittée.')
  }

  if (!response.ok) {
    throw new Error(`Impossible d’acquitter l’alerte (erreur ${response.status}).`)
  }
}
