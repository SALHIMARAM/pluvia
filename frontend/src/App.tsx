import { useCallback, useEffect, useRef, useState } from 'react'
import AlertsPanel from './features/console/AlertsPanel'
import { login, type LoginResponse } from './api/auth'
import { getSites, type SiteStatus } from './api/sites'
import { useSiteEvents, type SiteRiskEvent } from './shared/hooks/useSiteEvents'
import LoginPage from './app/LoginPage'
import SmsSubscriptionPage from './app/SmsSubscriptionPage'
import SitesMap from './features/console/SitesMap'
import StationHealth from './features/console/StationHealth'
import SiteHistory from './history/SiteHistory'
import './App.css'

const riskLabels = {
  normal: 'Normal',
  watch: 'Vigilance',
  warning: 'Alerte',
  critical: 'Critique',
} as const

const riskLevels = ['normal', 'watch', 'warning', 'critical'] as const
const HEALTH_REFRESH_INTERVAL_MS = 15_000

type SitesState =
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | { status: 'loaded'; sites: SiteStatus[] }

function App() {
  const [session, setSession] = useState<LoginResponse | null>(null)
  const [sitesState, setSitesState] = useState<SitesState>({ status: 'loading' })
  const [retryCount, setRetryCount] = useState(0)
  const [selectedSiteId, setSelectedSiteId] = useState<number | null>(null)
  const [healthRefreshKeys, setHealthRefreshKeys] = useState<Record<number, number>>({})
  const siteIdsRef = useRef<Set<number>>(new Set())
  const lastHealthRefreshRef = useRef<Map<number, number>>(new Map())

  const handleMapSiteSelect = useCallback((siteId: number) => {
    setSelectedSiteId(siteId)
    document.getElementById('site-history')?.scrollIntoView({
      behavior: 'smooth',
      block: 'start',
    })
  }, [])

  useEffect(() => {
    if (!session || session.role === 'citizen') {
      return
    }

    let isCurrentRequest = true
    setSitesState({ status: 'loading' })

    getSites()
      .then((sites) => {
        if (isCurrentRequest) {
          setSitesState({ status: 'loaded', sites })
        }
      })
      .catch((error: unknown) => {
        if (isCurrentRequest) {
          setSitesState({
            status: 'error',
            message: error instanceof Error
              ? error.message
              : 'Une erreur inattendue empêche le chargement des sites.',
          })
        }
      })

    return () => {
      isCurrentRequest = false
    }
  }, [session, retryCount])

  useEffect(() => {
    siteIdsRef.current = new Set(
      sitesState.status === 'loaded'
        ? sitesState.sites.map((site) => site.site_id)
        : [],
    )
  }, [sitesState])

  const handleSiteRiskEvent = useCallback((event: SiteRiskEvent) => {
    if (!siteIdsRef.current.has(event.site_id)) {
      return
    }

    setSitesState((current) => {
      if (current.status !== 'loaded') {
        return current
      }

      return {
        status: 'loaded',
        sites: current.sites.map((site) => site.site_id === event.site_id
          ? {
              ...site,
              risk_level: event.level,
              risk_confidence: event.confidence,
              rate_of_rise: event.rate_of_rise,
              probability: event.probability,
            }
          : site),
      }
    })

    const now = Date.now()
    const lastRefresh = lastHealthRefreshRef.current.get(event.site_id) ?? 0
    if (now - lastRefresh >= HEALTH_REFRESH_INTERVAL_MS) {
      lastHealthRefreshRef.current.set(event.site_id, now)
      setHealthRefreshKeys((current) => ({
        ...current,
        [event.site_id]: (current[event.site_id] ?? 0) + 1,
      }))
    }
  }, [])

  const eventsEnabled =
    session !== null &&
    session.role !== 'citizen' &&
    sitesState.status === 'loaded'
  const {
    connectionState: eventsConnectionState,
    error: eventsError,
  } = useSiteEvents(eventsEnabled, handleSiteRiskEvent)

  const sites = sitesState.status === 'loaded' ? sitesState.sites : []
  const riskCounts = Object.fromEntries(
    riskLevels.map((level) => [
      level,
      sites.filter((site) => site.risk_level === level).length,
    ]),
  )

  async function handleLogin(email: string, password: string) {
    const result = await login(email, password)
    setSession(result)
    return result
  }

  function handleLogout() {
    setSession(null)
    setSelectedSiteId(null)
  }

  if (!session) {
    return <LoginPage onLogin={handleLogin} />
  }

  if (session.role === 'citizen') {
    return (
      <SmsSubscriptionPage
        accessToken={session.access_token}
        onLogout={handleLogout}
      />
    )
  }

  return (
    <main className="dashboard">
      <header className="topbar">
        <a className="brand" href="/" aria-label="Pluvia, accueil">
          <span className="brand-mark" aria-hidden="true">P</span>
          <span>pluvia<span className="brand-period">.</span></span>
        </a>
        <div className="topbar-right">
          <span className="user-role">{session.role}</span>
          <button className="logout-button" type="button" onClick={handleLogout}>
            Déconnexion
          </button>
        </div>
      </header>

      <section className="page-heading" aria-labelledby="page-title">
        <div>
          <p className="eyebrow">CONSOLE OPÉRATEUR <span>/</span> GRAND TUNIS</p>
          <h1 id="page-title">Surveillance des sites</h1>
          <p className="page-description">
            État des points de mesure et niveaux de risque en temps réel.
          </p>
        </div>
        <div className="connection-indicators">
          <div className={`connection-status connection-${sitesState.status}`}>
            <span />
            {sitesState.status === 'loaded'
              ? 'API connectée'
              : sitesState.status === 'error'
                ? 'API indisponible'
                : 'Chargement des sites'}
          </div>
          {eventsEnabled && (
            <p
              className={`event-stream-status event-stream-${eventsConnectionState}${eventsError ? ' has-error' : ''}`}
              role="status"
            >
              <span aria-hidden="true" />
              {eventsError ?? (
                eventsConnectionState === 'connected'
                  ? 'Temps réel connecté'
                  : eventsConnectionState === 'connecting'
                    ? 'Connexion au flux temps réel…'
                    : eventsConnectionState === 'reconnecting'
                      ? 'Flux temps réel indisponible — reconnexion automatique'
                      : 'Connexion au flux temps réel…'
              )}
            </p>
          )}
        </div>
      </section>

      {sitesState.status === 'loading' && (
        <p className="data-state" role="status">Chargement des sites…</p>
      )}
      {sitesState.status === 'error' && (
        <div className="data-state data-error" role="alert">
          <p>{sitesState.message}</p>
          <button type="button" onClick={() => setRetryCount((count) => count + 1)}>
            Réessayer
          </button>
        </div>
      )}
      {sitesState.status === 'loaded' && (
        <>
          <section className="summary-grid" aria-label="Résumé des risques">
            <article className="summary-card">
              <span className="summary-label">Sites surveillés</span>
              <strong>{sites.length.toString().padStart(2, '0')}</strong>
              <span className="summary-foot">dans le Grand Tunis</span>
            </article>
            {riskLevels.map((level) => (
              <article className={`summary-card summary-${level}`} key={level}>
                <span className="summary-label">{riskLabels[level]}</span>
                <strong>{riskCounts[level]}</strong>
                <span className="summary-foot">{
                  level === 'normal' ? 'aucune action requise' : 'site(s) concerné(s)'
                }</span>
              </article>
            ))}
          </section>

          {sites.length > 0 ? (
            <section className="map-section" aria-labelledby="map-heading">
              <div className="map-heading">
                <div>
                  <h2 id="map-heading">Carte des sites</h2>
                  <p>Emplacement et niveau de risque de chaque station</p>
                </div>
                <ul className="map-legend" aria-label="Légende des risques">
                  {riskLevels.map((level) => (
                    <li className="map-legend-item" key={level}>
                      <span className={`legend-dot legend-${level}`} />
                      {riskLabels[level]}
                    </li>
                  ))}
                </ul>
              </div>
              <SitesMap
                sites={sites}
                onSiteSelect={handleMapSiteSelect}
              />
            </section>
          ) : (
            <p className="data-state">Aucun site n’est retourné par l’API.</p>
          )}

          {sites.length > 0 && (
            <SiteHistory
              sites={sites}
              accessToken={session.access_token}
              selectedSiteId={selectedSiteId ?? sites[0]?.site_id ?? 0}
              onSiteSelect={setSelectedSiteId}
            />
          )}

          <section className="sites-section" aria-labelledby="sites-heading">
            <div className="section-heading">
              <div>
                <h2 id="sites-heading">État des stations</h2>
                <p>Dernières mesures reçues pour chaque site</p>
              </div>
              <span className="site-count">{sites.length} sites</span>
            </div>

            {sites.length > 0 ? (
              <div className="table-scroll">
                <table>
                  <thead>
                    <tr>
                      <th scope="col">Site</th>
                      <th scope="col">Niveau de risque</th>
                      <th scope="col">Niveau d’eau</th>
                      <th scope="col">Hausse</th>
                      <th scope="col">Batterie</th>
                      <th scope="col">Santé de la sonde</th>
                      <th scope="col">Dernière mesure</th>
                    </tr>
                  </thead>
                  <tbody>
                    {sites.map((site) => (
                      <tr key={site.site_id}>
                        <td>
                          <div className="site-name">{site.name}</div>
                          <div className="site-coordinates">
                            {site.lat.toFixed(3)}° N, {site.lon.toFixed(3)}° E
                          </div>
                        </td>
                        <td>
                          <span className={`risk-badge risk-${site.risk_level ?? 'unknown'}`}>
                            <span className="risk-dot" />
                            {site.risk_level ? riskLabels[site.risk_level] : 'Indisponible'}
                          </span>
                        </td>
                        <td>
                          <span className="measurement">
                            {site.water_level_cm ?? '—'}
                            {site.water_level_cm !== null && <small> cm</small>}
                          </span>
                          <span className="measurement-detail">
                            Seuil critique {site.h_crit_cm ?? '—'}
                            {site.h_crit_cm !== null && ' cm'}
                          </span>
                        </td>
                        <td className="rise-value">
                          {site.rate_of_rise === null ? '—' : `+${site.rate_of_rise}`}
                          {site.rate_of_rise !== null && <small> cm/h</small>}
                        </td>
                        <td>
                          <span className="battery-value">
                            {site.battery_v === null ? '—' : `${site.battery_v} V`}
                          </span>
                          <span className="measurement-detail">
                            {site.reading_confidence === null
                              ? 'Confiance indisponible'
                              : `Confiance ${Math.round(site.reading_confidence * 100)}%`}
                          </span>
                        </td>
                        <td>
                          <StationHealth
                              siteId={site.site_id}
                              siteName={site.name}
                              accessToken={session.access_token}
                              refreshKey={healthRefreshKeys[site.site_id] ?? 0}
                          />
                        </td>
                        <td>
                          <span className="reading-time">
                            {site.reading_time
                              ? new Date(site.reading_time).toLocaleTimeString('fr-TN', {
                                  hour: '2-digit',
                                  minute: '2-digit',
                                })
                              : 'Aucune mesure'}
                          </span>
                          <span className="measurement-detail">
                            {site.probability === null
                              ? 'Probabilité indisponible'
                              : `Probabilité ${Math.round(site.probability * 100)}%`}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="data-state">Aucune station à afficher.</p>
            )}
          </section>
        </>
      )}

      {session.role === 'authority' && (
        <AlertsPanel
          accessToken={session.access_token}
          sites={sites}
        />
      )}

      <footer className="dashboard-footer">
        <span>PLUVIA <span className="footer-divider">·</span> Surveillance des risques d’inondation</span>
        <span>Données fournies par l’API Pluvia.</span>
      </footer>
    </main>
  )
}

export default App
