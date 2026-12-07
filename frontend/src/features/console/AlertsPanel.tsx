import { useEffect, useState } from 'react'
import {
  acknowledgeAlert,
  getAlerts,
  type AlertStatus,
  type ReleaseReason,
  type SiteAlert,
} from '../../api/alerts'
import type { SiteStatus } from '../../api/sites'

interface AlertsPanelProps {
  accessToken: string
  sites: SiteStatus[]
}

type AlertsState =
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | { status: 'loaded'; alerts: SiteAlert[] }

type AlertStatusFilter = AlertStatus | 'default'

const alertStatuses: Array<{ value: AlertStatus; label: string }> = [
  { value: 'pending', label: 'En attente' },
  { value: 'acknowledged', label: 'Acquittées' },
  { value: 'sent', label: 'Envoyées' },
  { value: 'dismissed', label: 'Clôturées' },
]

const statusLabels: Record<AlertStatus, string> = {
  pending: 'En attente',
  acknowledged: 'Acquittée',
  sent: 'Envoyée',
  dismissed: 'Clôturée',
}

const releaseReasonLabels: Record<ReleaseReason, string> = {
  acknowledged: 'Après acquittement',
  auto_timeout: 'Après expiration du délai',
}

function isAlertStatusFilter(value: string): value is AlertStatusFilter {
  return value === 'default' || alertStatuses.some((status) => status.value === value)
}

const riskLabels = {
  normal: 'Normal',
  watch: 'Vigilance',
  warning: 'Alerte',
  critical: 'Critique',
} as const

function formatTimestamp(value: string) {
  return new Date(value).toLocaleString('fr-TN', {
    dateStyle: 'medium',
    timeStyle: 'short',
  })
}

function AlertsPanel({ accessToken, sites }: AlertsPanelProps) {
  const [statusFilter, setStatusFilter] = useState<AlertStatusFilter>('default')
  const [alertsState, setAlertsState] = useState<AlertsState>({ status: 'loading' })
  const [retryCount, setRetryCount] = useState(0)
  const [acknowledgingIds, setAcknowledgingIds] = useState<Set<number>>(
    () => new Set(),
  )
  const [actionErrors, setActionErrors] = useState<Record<number, string>>({})
  const [notice, setNotice] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    let isCurrentRequest = true
    setAlertsState({ status: 'loading' })
    setActionErrors({})

    getAlerts(
      accessToken,
      statusFilter === 'default' ? undefined : statusFilter,
      controller.signal,
    )
      .then((alerts) => {
        if (isCurrentRequest) {
          setAlertsState({ status: 'loaded', alerts })
        }
      })
      .catch((error: unknown) => {
        if (
          isCurrentRequest &&
          !(error instanceof DOMException && error.name === 'AbortError')
        ) {
          setAlertsState({
            status: 'error',
            message: error instanceof Error
              ? error.message
              : 'Une erreur inattendue empêche le chargement des alertes.',
          })
        }
      })

    return () => {
      isCurrentRequest = false
      controller.abort()
    }
  }, [accessToken, retryCount, statusFilter])

  async function handleAcknowledge(alert: SiteAlert) {
    setNotice('')
    setActionErrors((current) => {
      const next = { ...current }
      delete next[alert.id]
      return next
    })
    setAcknowledgingIds((current) => new Set(current).add(alert.id))
    setAlertsState((current) => current.status === 'loaded'
      ? {
          status: 'loaded',
          alerts: current.alerts.map((item) => item.id === alert.id
            ? {
                ...item,
                status: 'acknowledged',
                acknowledged_at: new Date().toISOString(),
              }
            : item),
        }
      : current)

    try {
      await acknowledgeAlert(alert.id, accessToken)
      setNotice(`Alerte #${alert.id} acquittée.`)
      setRetryCount((count) => count + 1)
    } catch (error) {
      setAlertsState((current) => current.status === 'loaded'
        ? {
            status: 'loaded',
            alerts: current.alerts.map((item) => item.id === alert.id ? alert : item),
          }
        : current)
      setActionErrors((current) => ({
        ...current,
        [alert.id]: error instanceof Error
          ? error.message
          : 'Une erreur inattendue empêche l’acquittement.',
      }))
    } finally {
      setAcknowledgingIds((current) => {
        const next = new Set(current)
        next.delete(alert.id)
        return next
      })
    }
  }

  const alerts = alertsState.status === 'loaded' ? alertsState.alerts : []

  return (
    <section className="alerts-section" aria-labelledby="alerts-heading">
      <header className="alerts-heading">
        <div>
          <h2 id="alerts-heading">Alertes</h2>
          <p>Alertes récentes pour les sites surveillés</p>
        </div>
        <label className="alerts-filter">
          <span>Statut</span>
          <select
            value={statusFilter}
            onChange={(event) => {
              setNotice('')
              const nextStatus = event.currentTarget.value
              if (isAlertStatusFilter(nextStatus)) {
                setStatusFilter(nextStatus)
              }
            }}
            disabled={acknowledgingIds.size > 0}
          >
            <option value="default">En attente (par défaut)</option>
            {alertStatuses.filter((status) => status.value !== 'pending').map((status) => (
              <option key={status.value} value={status.value}>{status.label}</option>
            ))}
          </select>
        </label>
      </header>

      {notice && <p className="alerts-notice" role="status">{notice}</p>}
      {alertsState.status === 'loading' && (
        <p className="alerts-state" role="status">Chargement des alertes…</p>
      )}
      {alertsState.status === 'error' && (
        <div className="alerts-state alerts-error" role="alert">
          <p>{alertsState.message}</p>
          <button type="button" onClick={() => setRetryCount((count) => count + 1)}>
            Réessayer
          </button>
        </div>
      )}
      {alertsState.status === 'loaded' && alerts.length === 0 && (
        <p className="alerts-state">Aucune alerte pour ce statut.</p>
      )}
      {alertsState.status === 'loaded' && alerts.length > 0 && (
        <div className="alerts-list">
          {alerts.map((alert) => {
            const siteName = sites.find((site) => site.site_id === alert.site_id)?.name
              ?? `Site #${alert.site_id}`
            const canAcknowledge =
              alert.status === 'pending' &&
              alert.acknowledged_at === null &&
              alert.acknowledged_by === null

            return (
              <article
                className={`alert-card alert-level-${alert.level}`}
                key={alert.id}
              >
                <div className="alert-card-header">
                  <div>
                    <p className="alert-site-name">{siteName}</p>
                    <p className="alert-site-id">Site #{alert.site_id}</p>
                  </div>
                  <span className={`risk-badge risk-${alert.level}`}>
                    <span className="risk-dot" />
                    {riskLabels[alert.level]}
                  </span>
                </div>

                <div className="alert-meta">
                  <span className={`alert-status alert-status-${alert.status}`}>
                    {statusLabels[alert.status]}
                  </span>
                  <time dateTime={alert.created_at}>
                    {formatTimestamp(alert.created_at)}
                  </time>
                </div>

                <p className="alert-message">{alert.message}</p>
                {alert.recommended_action && (
                  <p className="alert-recommended-action">
                    <strong>Action recommandée :</strong> {alert.recommended_action}
                  </p>
                )}
                {alert.needs_verification && (
                  <p className="alert-verification">
                    Vérification sur site requise avant diffusion.
                  </p>
                )}
                {alert.confidence !== undefined && alert.confidence !== null && (
                  <p className="alert-confidence">
                    Confiance du risque : {Math.round(alert.confidence * 100)}%
                  </p>
                )}
                {alert.release_reason && (
                  <p className="alert-release-reason">
                    Diffusion : {releaseReasonLabels[alert.release_reason]}
                  </p>
                )}
                {alert.sms_sent_at && (
                  <p className="alert-sms-sent">
                    SMS envoyé le{' '}
                    <time dateTime={alert.sms_sent_at}>
                      {formatTimestamp(alert.sms_sent_at)}
                    </time>
                  </p>
                )}

                {actionErrors[alert.id] && (
                  <p className="alert-action-error" role="alert">
                    {actionErrors[alert.id]}
                  </p>
                )}
                {canAcknowledge && (
                  <button
                    className="alert-acknowledge"
                    type="button"
                    disabled={acknowledgingIds.has(alert.id)}
                    onClick={() => void handleAcknowledge(alert)}
                  >
                    {acknowledgingIds.has(alert.id) ? 'Acquittement…' : 'Acquitter'}
                  </button>
                )}
              </article>
            )
          })}
        </div>
      )}
    </section>
  )
}

export default AlertsPanel
