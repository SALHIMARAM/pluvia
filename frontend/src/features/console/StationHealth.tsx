import { useEffect, useState } from 'react'
import { getSiteHealth, type SiteHealth } from '../../api/siteHealth'

interface StationHealthProps {
  siteId: number
  siteName: string
  accessToken: string
  refreshKey: number
}

type HealthState =
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | { status: 'loaded'; health: SiteHealth }

function formatLastSeen(value: string) {
  const timestamp = new Date(value)
  return Number.isNaN(timestamp.getTime())
    ? 'Date indisponible'
    : timestamp.toLocaleString('fr-TN', { dateStyle: 'medium', timeStyle: 'short' })
}

function StationHealth({
  siteId,
  siteName,
  accessToken,
  refreshKey,
}: StationHealthProps) {
  const [state, setState] = useState<HealthState>({ status: 'loading' })
  const [retryCount, setRetryCount] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    let isCurrentRequest = true
    setState({ status: 'loading' })

    getSiteHealth(siteId, accessToken, controller.signal)
      .then((health) => {
        if (isCurrentRequest) {
          setState({ status: 'loaded', health })
        }
      })
      .catch((error: unknown) => {
        if (
          isCurrentRequest &&
          !(error instanceof DOMException && error.name === 'AbortError')
        ) {
          setState({
            status: 'error',
            message: error instanceof Error
              ? error.message
              : 'Une erreur inattendue empêche le chargement de la santé.',
          })
        }
      })

    return () => {
      isCurrentRequest = false
      controller.abort()
    }
  }, [accessToken, refreshKey, retryCount, siteId])

  if (state.status === 'loading') {
    return <p className="station-health-loading" role="status">Chargement…</p>
  }

  if (state.status === 'error') {
    return (
      <div className="station-health-error" role="alert">
        <span>Statut indisponible : {state.message}</span>
        <button
          type="button"
          aria-label={`Réessayer le statut de ${siteName}`}
          onClick={() => setRetryCount((count) => count + 1)}
        >
          Réessayer
        </button>
      </div>
    )
  }

  return (
    <div className="station-health">
      <span className={`station-health-status ${state.health.online ? 'is-online' : 'is-offline'}`}>
        <span aria-hidden="true" />
        {state.health.online ? 'En ligne' : 'Hors ligne'}
      </span>
      <span className="station-health-last-seen">
        Dernier contact :{' '}
        {state.health.last_seen
          ? formatLastSeen(state.health.last_seen)
          : 'Jamais'}
      </span>
    </div>
  )
}

export default StationHealth
