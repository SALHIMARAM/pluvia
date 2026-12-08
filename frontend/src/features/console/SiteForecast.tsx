import { useEffect, useState } from 'react'
import { getSiteForecast, type SiteForecast as SiteForecastResult } from '../../api/forecast'

interface SiteForecastProps {
  siteId: number
  accessToken: string
}

type ForecastState =
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | { status: 'loaded'; forecast: SiteForecastResult }

const predictedLabels = {
  flood_likely: 'Risque élevé',
  no_flood_expected: 'Risque faible',
  insufficient_data: 'Données insuffisantes',
} as const

function SiteForecast({ siteId, accessToken }: SiteForecastProps) {
  const [state, setState] = useState<ForecastState>({ status: 'loading' })
  const [retryCount, setRetryCount] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    let isCurrentRequest = true
    setState({ status: 'loading' })

    getSiteForecast(siteId, accessToken, controller.signal)
      .then((forecast) => {
        if (isCurrentRequest) {
          setState({ status: 'loaded', forecast })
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
              : 'Une erreur inattendue empêche le chargement de la prévision.',
          })
        }
      })

    return () => {
      isCurrentRequest = false
      controller.abort()
    }
  }, [accessToken, retryCount, siteId])

  if (state.status === 'loading') {
    return (
      <section className="site-forecast-card site-forecast-loading" role="status">
        <h3>Prédiction / Risque</h3>
        <p>Chargement de la prévision…</p>
      </section>
    )
  }

  if (state.status === 'error') {
    return (
      <section className="site-forecast-card site-forecast-error" role="alert">
        <div>
          <h3>Prédiction / Risque</h3>
          <p>{state.message}</p>
        </div>
        <button type="button" onClick={() => setRetryCount((count) => count + 1)}>
          Réessayer
        </button>
      </section>
    )
  }

  const { forecast } = state
  const probability = forecast.probability === null
    ? '—'
    : `${Math.round(forecast.probability * 100)}%`

  return (
    <section className="site-forecast-card" aria-label="Prédiction du risque d’inondation">
      <div className="site-forecast-copy">
        <h3>Prédiction / Risque</h3>
        <p>
          Probabilité d’atteindre le seuil critique dans les {forecast.horizon_min} prochaines minutes.
        </p>
        <small className="site-forecast-caveat">
          Modèle expérimental entraîné sur données synthétiques.
        </small>
        <small>
          Calculée à {new Date(forecast.generated_at).toLocaleTimeString('fr-TN', {
            hour: '2-digit',
            minute: '2-digit',
          })}
        </small>
      </div>
      <div className={`site-forecast-result is-${forecast.predicted_label}`}>
        <strong>{probability}</strong>
        <span>{predictedLabels[forecast.predicted_label]}</span>
      </div>
    </section>
  )
}

export default SiteForecast
