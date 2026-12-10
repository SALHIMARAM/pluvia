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
  flood_likely: 'High Risk',
  no_flood_expected: 'Low Risk',
  insufficient_data: 'Insufficient Data',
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
              : 'Unable to load flood forecast.',
          })
        }
      })

    return () => {
      isCurrentRequest = false
      controller.abort()
    }
  }, [accessToken, retryCount, siteId])

  useEffect(() => {
    const timer = window.setInterval(() => {
      getSiteForecast(siteId, accessToken)
        .then((forecast) => {
          setState({ status: 'loaded', forecast })
        })
        .catch(() => {})
    }, 4000)
    return () => window.clearInterval(timer)
  }, [accessToken, siteId])

  if (state.status === 'loading') {
    return (
      <section className="site-forecast-card site-forecast-loading" role="status">
        <h3>AI Flood Forecast</h3>
        <p>Loading forecast…</p>
      </section>
    )
  }

  if (state.status === 'error') {
    return (
      <section className="site-forecast-card site-forecast-error" role="alert">
        <div>
          <h3>AI Flood Forecast</h3>
          <p>{state.message}</p>
        </div>
        <button type="button" onClick={() => setRetryCount((count) => count + 1)}>
          Retry
        </button>
      </section>
    )
  }

  const { forecast } = state
  const pct = forecast.probability === null ? 0 : Math.round(forecast.probability * 100)
  const probabilityText = forecast.probability === null ? '—' : `${pct}%`
  const accent =
    forecast.predicted_label === 'insufficient_data'
      ? '#64748b'
      : pct >= 70
        ? '#dc2626'
        : pct >= 35
          ? '#d97706'
          : '#16a34a'

  const radius = 32
  const circumference = 2 * Math.PI * radius
  const dashOffset = circumference * (1 - pct / 100)

  return (
    <section
      aria-label="Flood Risk Forecast"
      style={{
        display: 'flex',
        justifyContent: 'space-between',
        alignItems: 'center',
        gap: '16px',
        padding: '16px 20px',
        borderRadius: '12px',
        background: '#f8fafc',
        border: '1px solid #e2e8f0',
        borderLeft: `4px solid ${accent}`,
        marginBottom: '14px',
      }}
    >
      <div style={{ flex: 1 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '6px' }}>
          <span
            style={{
              fontSize: '11px',
              fontWeight: 700,
              letterSpacing: '0.04em',
              padding: '2px 8px',
              borderRadius: '999px',
              background: '#e0f2fe',
              color: '#0369a1',
            }}
          >
            AI · XGBOOST · {forecast.horizon_min} MIN HORIZON
          </span>
          <span style={{ fontSize: '12px', color: '#64748b' }}>
            Updated {new Date(forecast.generated_at).toLocaleTimeString('en-US', {
              hour: '2-digit',
              minute: '2-digit',
              second: '2-digit',
            })}
          </span>
        </div>

        <h3 style={{ margin: '0 0 4px 0', fontSize: '15px', fontWeight: 700, color: '#0f172a' }}>
          Overflow Risk Prediction ({forecast.horizon_min} min)
        </h3>
        <p style={{ margin: '0 0 10px 0', fontSize: '13px', color: '#475569' }}>
          Probability of reaching the critical water threshold based on real-time telemetry.
        </p>

        <div style={{ height: '6px', borderRadius: '999px', background: '#e2e8f0', overflow: 'hidden' }}>
          <div
            style={{
              width: `${forecast.probability === null ? 0 : pct}%`,
              height: '100%',
              background: accent,
              transition: 'width 0.4s ease',
            }}
          />
        </div>
      </div>

      <div
        style={{
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          minWidth: '108px',
        }}
      >
        <svg width="80" height="80" viewBox="0 0 80 80" aria-hidden="true">
          <circle cx="40" cy="40" r={radius} fill="none" stroke="#e2e8f0" strokeWidth="7" />
          <circle
            cx="40"
            cy="40"
            r={radius}
            fill="none"
            stroke={accent}
            strokeWidth="7"
            strokeLinecap="round"
            strokeDasharray={circumference}
            strokeDashoffset={dashOffset}
            transform="rotate(-90 40 40)"
          />
          <text
            x="40"
            y="45"
            textAnchor="middle"
            fill="#0f172a"
            fontSize="16"
            fontWeight="700"
          >
            {probabilityText}
          </text>
        </svg>
        <span
          style={{
            marginTop: '4px',
            fontSize: '12px',
            fontWeight: 700,
            color: accent,
          }}
        >
          {predictedLabels[forecast.predicted_label]}
        </span>
      </div>
    </section>
  )
}

export default SiteForecast
