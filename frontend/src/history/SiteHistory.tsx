import { useEffect, useState } from 'react'
import type { LoginResponse } from '../api/auth'
import type { SiteStatus } from '../api/sites'
import { getSiteReadings, type SiteReading } from '../api/readings'
import SiteForecast from '../features/console/SiteForecast'

interface SiteHistoryProps {
  sites: SiteStatus[]
  accessToken: LoginResponse['access_token']
  selectedSiteId: number
  onSiteSelect: (siteId: number) => void
}

type ReadingsState =
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | { status: 'loaded'; readings: SiteReading[] }

const chart = {
  width: 760,
  height: 280,
  left: 58,
  right: 738,
  top: 20,
  bottom: 232,
}

function formatTime(value: string) {
  return new Date(value).toLocaleString('fr-TN', {
    day: '2-digit',
    month: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  })
}

function SiteHistory({
  sites,
  accessToken,
  selectedSiteId,
  onSiteSelect,
}: SiteHistoryProps) {
  const [retryCount, setRetryCount] = useState(0)
  const [readingsState, setReadingsState] = useState<ReadingsState>({
    status: 'loading',
  })
  const selectedSite = sites.find((site) => site.site_id === selectedSiteId) ?? sites[0]

  useEffect(() => {
    const controller = new AbortController()
    let isCurrentRequest = true
    setReadingsState({ status: 'loading' })

    getSiteReadings(selectedSiteId, accessToken, controller.signal)
      .then((readings) => {
        if (isCurrentRequest) {
          setReadingsState({ status: 'loaded', readings })
        }
      })
      .catch((error: unknown) => {
        if (
          isCurrentRequest &&
          !(error instanceof DOMException && error.name === 'AbortError')
        ) {
          setReadingsState({
            status: 'error',
            message: error instanceof Error
              ? error.message
              : 'Une erreur inattendue empêche le chargement de l’historique.',
          })
        }
      })

    return () => {
      isCurrentRequest = false
      controller.abort()
    }
  }, [accessToken, retryCount, selectedSiteId])

  const readings = readingsState.status === 'loaded'
    ? [...readingsState.readings]
        .filter((reading) => Number.isFinite(Date.parse(reading.time)))
        .sort((left, right) => Date.parse(left.time) - Date.parse(right.time))
    : []
  const levels = readings.map((reading) => reading.water_level_cm)
  const threshold = selectedSite.h_crit_cm
  const hasChartValues = levels.length > 0 || threshold !== null
  const minReading = hasChartValues
    ? Math.min(...levels, ...(threshold === null ? [] : [threshold]))
    : 0
  const maxReading = hasChartValues
    ? Math.max(...levels, ...(threshold === null ? [] : [threshold]))
    : 10
  const padding = minReading === maxReading
    ? Math.max(minReading * 0.1, 10)
    : (maxReading - minReading) * 0.12
  const minLevel = Math.max(0, minReading - padding)
  const maxLevel = maxReading + padding
  const levelRange = maxLevel - minLevel
  const points = readings.map((reading, index) => {
    const x = readings.length === 1
      ? (chart.left + chart.right) / 2
      : chart.left + (index / (readings.length - 1)) * (chart.right - chart.left)
    const y = chart.bottom - ((reading.water_level_cm - minLevel) / levelRange) *
      (chart.bottom - chart.top)

    return { x, y, reading }
  })
  const linePoints = points.map(({ x, y }) => `${x},${y}`).join(' ')
  const thresholdY = threshold === null
    ? null
    : chart.bottom - ((threshold - minLevel) / levelRange) * (chart.bottom - chart.top)
  const timeLabels = [...new Set([
    0,
    Math.floor((readings.length - 1) / 2),
    readings.length - 1,
  ])]

  return (
    <section
      className="history-section"
      id="site-history"
      aria-labelledby="history-heading"
    >
      <header className="history-heading">
        <div>
          <h2 id="history-heading">Historique des mesures</h2>
          <p>Évolution du niveau d’eau relevé par la station</p>
        </div>
        <label className="history-site-select">
          <span>Site</span>
          <select
            value={selectedSiteId}
            onChange={(event) => onSiteSelect(Number(event.target.value))}
          >
            {sites.map((site) => (
              <option key={site.site_id} value={site.site_id}>{site.name}</option>
            ))}
          </select>
        </label>
      </header>

      <SiteForecast siteId={selectedSiteId} accessToken={accessToken} />

      <div className="history-chart-legend">
        <span><i className="history-line-key" />Niveau d’eau (cm)</span>
        {threshold !== null && (
          <span><i className="history-threshold-key" />Seuil critique ({threshold} cm)</span>
        )}
        {readingsState.status === 'loaded' && (
          <span className="history-reading-count">{readings.length} mesures</span>
        )}
      </div>

      {readingsState.status === 'loading' && (
        <p className="history-state" role="status">Chargement de l’historique…</p>
      )}
      {readingsState.status === 'error' && (
        <div className="history-state history-error" role="alert">
          <p>{readingsState.message}</p>
          <button type="button" onClick={() => setRetryCount((count) => count + 1)}>
            Réessayer
          </button>
        </div>
      )}
      {readingsState.status === 'loaded' && readings.length === 0 && (
        <p className="history-state">Aucune mesure disponible pour ce site.</p>
      )}
      {readingsState.status === 'loaded' && readings.length > 0 && (
        <div className="history-chart">
          <svg
            viewBox={`0 0 ${chart.width} ${chart.height}`}
            role="img"
            aria-label={`Historique du niveau d’eau pour ${selectedSite.name}`}
          >
            {[0, 1, 2, 3].map((step) => {
              const y = chart.top + (step / 3) * (chart.bottom - chart.top)
              const value = maxLevel - (step / 3) * levelRange

              return (
                <g key={step}>
                  <line
                    className="history-grid-line"
                    x1={chart.left}
                    x2={chart.right}
                    y1={y}
                    y2={y}
                  />
                  <text className="history-axis-label history-y-label" x={chart.left - 10} y={y + 4}>
                    {value.toFixed(0)}
                  </text>
                </g>
              )
            })}

            {thresholdY !== null && (
              <line
                className="history-threshold-line"
                x1={chart.left}
                x2={chart.right}
                y1={thresholdY}
                y2={thresholdY}
              />
            )}

            {points.length > 1 && (
              <polyline className="history-data-line" points={linePoints} />
            )}

            {points.map(({ x, y, reading }) => (
              <circle
                className="history-data-point"
                cx={x}
                cy={y}
                key={`${reading.time}-${reading.device_id}`}
                r="4"
              >
                <title>{`${formatTime(reading.time)} · ${reading.water_level_cm} cm`}</title>
              </circle>
            ))}

            {timeLabels.map((index) => {
              const point = points[index]
              if (!point) {
                return null
              }

              return (
                <text
                  className="history-axis-label history-time-label"
                  key={index}
                  x={point.x}
                  y={chart.bottom + 25}
                  textAnchor={index === 0 ? 'start' : index === readings.length - 1 ? 'end' : 'middle'}
                >
                  {formatTime(point.reading.time)}
                </text>
              )
            })}
          </svg>
        </div>
      )}
    </section>
  )
}

export default SiteHistory
