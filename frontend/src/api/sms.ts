import { API_BASE_URL } from './config'

export interface SmsSubscriptionStatus {
  enabled: boolean
  phone_masked: string | null
  opted_in_at: string | null
  opted_out_at: string | null
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function isNullableString(value: unknown): value is string | null {
  return value === null || typeof value === 'string'
}

function isSubscriptionStatus(value: unknown): value is SmsSubscriptionStatus {
  return (
    isRecord(value) &&
    typeof value.enabled === 'boolean' &&
    isNullableString(value.phone_masked) &&
    isNullableString(value.opted_in_at) &&
    isNullableString(value.opted_out_at)
  )
}

function getApiError(status: number): Error {
  if (status === 401) {
    return new Error('Session expirée. Veuillez vous reconnecter.')
  }
  if (status === 403) {
    return new Error('L’abonnement SMS est réservé aux comptes citizen.')
  }
  if (status === 422) {
    return new Error('Le numéro doit être au format international E.164 avec votre consentement.')
  }

  return new Error(`Impossible de traiter l’abonnement SMS (erreur ${status}).`)
}

async function fetchWithNetworkMessage(
  input: RequestInfo | URL,
  init: RequestInit,
): Promise<Response> {
  try {
    return await fetch(input, init)
  } catch (error) {
    if (error instanceof TypeError) {
      throw new Error(
        'API Pluvia inaccessible. Vérifiez que le backend fonctionne sur le port 8000.',
      )
    }

    throw error
  }
}

export async function getSmsSubscription(
  accessToken: string,
  signal?: AbortSignal,
): Promise<SmsSubscriptionStatus> {
  const response = await fetchWithNetworkMessage(
    `${API_BASE_URL}/sms/subscription`,
    {
      headers: { Authorization: `Bearer ${accessToken}` },
      signal,
    },
  )

  if (!response.ok) {
    throw getApiError(response.status)
  }

  const result: unknown = await response.json()
  if (!isSubscriptionStatus(result)) {
    throw new Error('La réponse de l’API pour l’abonnement SMS est invalide.')
  }

  return result
}

export async function optInToSms(
  phone: string,
  accessToken: string,
): Promise<SmsSubscriptionStatus> {
  const response = await fetchWithNetworkMessage(
    `${API_BASE_URL}/sms/subscription`,
    {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${accessToken}`,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ phone, consent: true }),
    },
  )

  if (!response.ok) {
    throw getApiError(response.status)
  }

  const result: unknown = await response.json()
  if (!isSubscriptionStatus(result)) {
    throw new Error('La réponse de l’API pour l’abonnement SMS est invalide.')
  }

  return result
}

export async function optOutOfSms(accessToken: string): Promise<void> {
  const response = await fetchWithNetworkMessage(
    `${API_BASE_URL}/sms/subscription`,
    {
      method: 'DELETE',
      headers: { Authorization: `Bearer ${accessToken}` },
    },
  )

  if (!response.ok) {
    throw getApiError(response.status)
  }
}
