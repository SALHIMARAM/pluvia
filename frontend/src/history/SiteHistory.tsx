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
  return new Date(value).toLocaleString('en-US', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  })
}

function GaugeCard({
  label,
  valueText,
  value,
  min,
  max,
  color,
  subtitle,
}: {
  label: string
  valueText: string
  value: number
  min: number
  max: number
  color: string
  subtitle?: string
}) {
  const pct = Math.max(0, Math.min(1, (value - min) / (max - min || 1)))
  const r = 34
  const circ = Math.PI * r
  const dashOffset = circ * (1 - pct)

  return (
    <div
      style={{
        padding: '12px',
        borderRadius: '10px',
        border: '1px solid #e2e8f0',
        background: '#ffffff',
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        textAlign: 'center',
      }}
    >
      <div style={{ fontSize: '12px', fontWeight: 600, color: '#475569', marginBottom: '4px' }}>
        {label}
      </div>
      <svg width="90" height="54" viewBox="0 0 90 54" aria-hidden="true">
        <path
          d="M 11 46 A 34 34 0 0 1 79 46"
          fill="none"
          stroke="#e2e8f0"
          strokeWidth="8"
          strokeLinecap="round"
        />
        <path
          d="M 11 46 A 34 34 0 0 1 79 46"
          fill="none"
          stroke={color}
          strokeWidth="8"
          strokeLinecap="round"
          strokeDasharray={circ}
          strokeDashoffset={dashOffset}
        />
      </svg>
      <div style={{ fontSize: '18px', fontWeight: 700, color: '#0f172a', marginTop: '-6px' }}>
        {valueText}
      </div>
      {subtitle && (
        <div style={{ fontSize: '11px', color: '#64748b', marginTop: '2px' }}>{subtitle}</div>
      )}
    </div>
  )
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

  useEffect(() => {
    const timer = window.setInterval(() => {
      getSiteReadings(selectedSiteId, accessToken)
        .then((readings) => {
          setReadingsState({ status: 'loaded', readings })
        })
        .catch(() => {})
    }, 2000)
    return () => window.clearInterval(timer)
  }, [accessToken, selectedSiteId])

  const readings = readingsState.status === 'loaded'
    ? [...readingsState.readings]
        .filter((reading) => Number.isFinite(Date.parse(reading.time)))
        .sort((left, right) => Date.parse(left.time) - Date.parse(right.time))
        .slice(-30)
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
          <h2 id="history-heading">Measurement History</h2>
          <p>Real-time station water level evolution</p>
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

      {readings.length > 0 && (() => {
        const latest = readings[readings.length - 1]
        const statusOk = latest.status_flags === 0
        const waterColor = latest.water_level_cm >= 150 ? '#ef4444' : latest.water_level_cm >= 60 ? '#eab308' : '#22c55e'
        const rainColor = latest.rain_digital ? '#2563eb' : '#22c55e'
        const battColor = latest.battery_v < 3.4 ? '#ef4444' : latest.battery_v < 3.7 ? '#eab308' : '#22c55e'
        return (
          <div style={{ margin: '12px 0 16px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px', fontSize: '12px', color: '#64748b' }}>
              <span>Live Telemetry (2s refresh)</span>
              <span>Last reading: {formatTime(latest.time)}</span>
            </div>
            <div
              style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))',
                gap: '10px',
              }}
            >
              <GaugeCard
                label="Water Level"
                valueText={`${latest.water_level_cm.toFixed(1)} cm`}
                value={latest.water_level_cm}
                min={0}
                max={200}
                color={waterColor}
                subtitle={`Distance: ${latest.water_distance_cm.toFixed(1)} cm`}
              />
              <GaugeCard
                label="Temperature (DHT11)"
                valueText={`${latest.temp_c.toFixed(1)} °C`}
                value={latest.temp_c}
                min={0}
                max={50}
                color="#0284c7"
              />
              <GaugeCard
                label="Rain (YL-83)"
                valueText={`${latest.rain_analog} / 1023`}
                value={latest.rain_analog}
                min={0}
                max={1023}
                color={rainColor}
                subtitle={latest.rain_digital ? 'Rain detected' : 'Dry'}
              />
              <GaugeCard
                label="Battery"
                valueText={`${latest.battery_v.toFixed(2)} V`}
                value={latest.battery_v}
                min={3.0}
                max={4.3}
                color={battColor}
                subtitle={statusOk ? 'Sensor OK' : `Fault (${latest.status_flags})`}
              />
            </div>
          </div>
        )
      })()}

      <div className="history-chart-legend">
        <span><i className="history-line-key" />Water level (cm)</span>
        {threshold !== null && (
          <span><i className="history-threshold-key" />Critical threshold ({threshold} cm)</span>
        )}
        {readingsState.status === 'loaded' && (
          <span className="history-reading-count">{readings.length} readings</span>
        )}
      </div>

      {readingsState.status === 'loading' && (
        <p className="history-state" role="status">Loading history…</p>
      )}
      {readingsState.status === 'error' && (
        <div className="history-state history-error" role="alert">
          <p>{readingsState.message}</p>
          <button type="button" onClick={() => setRetryCount((count) => count + 1)}>
            Retry
          </button>
        </div>
      )}
      {readingsState.status === 'loaded' && readings.length === 0 && (
        <p className="history-state">No readings available for this site.</p>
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
