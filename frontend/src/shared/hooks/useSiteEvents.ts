import { useEffect, useRef, useState } from 'react'
import { SSE_URL } from '../../api/config'
import type { RiskLevel } from '../../api/sites'

export interface SiteRiskEvent {
  site_id: number
  time: string
  level: RiskLevel
  confidence: number | null
  rate_of_rise: number | null
  probability: number | null
  reason: string
}

export type SiteEventsConnectionState =
  | 'disabled'
  | 'connecting'
  | 'connected'
  | 'reconnecting'

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function isNullableFiniteNumber(value: unknown): value is number | null {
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

function isSiteRiskEvent(value: unknown): value is SiteRiskEvent {
  return (
    isRecord(value) &&
    Number.isSafeInteger(value.site_id) &&
    typeof value.site_id === 'number' &&
    value.site_id > 0 &&
    typeof value.time === 'string' &&
    Number.isFinite(Date.parse(value.time)) &&
    isRiskLevel(value.level) &&
    isNullableFiniteNumber(value.confidence) &&
    isNullableFiniteNumber(value.rate_of_rise) &&
    isNullableFiniteNumber(value.probability) &&
    typeof value.reason === 'string'
  )
}

export function useSiteEvents(
  enabled: boolean,
  onEvent: (event: SiteRiskEvent) => void,
): {
  connectionState: SiteEventsConnectionState
  error: string | null
} {
  const onEventRef = useRef(onEvent)
  const [connectionState, setConnectionState] =
    useState<SiteEventsConnectionState>('disabled')
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    onEventRef.current = onEvent
  }, [onEvent])

  useEffect(() => {
    if (!enabled) {
      setConnectionState('disabled')
      setError(null)
      return
    }

    let eventSource: EventSource | null = null
    let retryTimer: ReturnType<typeof setTimeout> | null = null
    let isActive = true

    function connect() {
      if (!isActive) {
        return
      }

      setConnectionState(eventSource ? 'reconnecting' : 'connecting')

      try {
        eventSource = new EventSource(SSE_URL)
      } catch (connectionError) {
        setConnectionState('reconnecting')
        setError(connectionError instanceof Error
          ? `Impossible d’ouvrir le flux temps réel : ${connectionError.message}`
          : 'Impossible d’ouvrir le flux temps réel.')
        retryTimer = setTimeout(connect, 3000)
        return
      }

      eventSource.onopen = () => {
        setConnectionState('connected')
        setError(null)
      }

      eventSource.onmessage = (message) => {
        let payload: unknown
        try {
          payload = JSON.parse(message.data)
        } catch {
          setError('Événement JSON invalide reçu du flux temps réel.')
          return
        }

        if (!isSiteRiskEvent(payload)) {
          setError('Événement de risque invalide reçu du flux temps réel.')
          return
        }

        setError(null)
        onEventRef.current(payload)
      }

      eventSource.onerror = () => {
        setConnectionState('reconnecting')
        setError('Flux temps réel indisponible. Reconnexion automatique en cours.')
      }
    }

    setConnectionState('connecting')
    setError(null)
    connect()

    return () => {
      isActive = false
      if (retryTimer !== null) {
        clearTimeout(retryTimer)
      }
      eventSource?.close()
    }
  }, [enabled])

  return { connectionState, error }
}
