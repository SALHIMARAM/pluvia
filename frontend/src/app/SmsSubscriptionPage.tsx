import { useEffect, useState, type FormEvent } from 'react'
import {
  getSmsSubscription,
  optInToSms,
  optOutOfSms,
  type SmsSubscriptionStatus,
} from '../api/sms'
import './SmsSubscriptionPage.css'

interface SmsSubscriptionPageProps {
  accessToken: string
  onLogout: () => void
}

type SubscriptionState =
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | { status: 'loaded'; subscription: SmsSubscriptionStatus }

type Feedback = { type: 'success' | 'error'; message: string } | null

function formatTimestamp(value: string | null) {
  if (!value) {
    return null
  }

  const timestamp = new Date(value)
  return Number.isNaN(timestamp.getTime())
    ? null
    : timestamp.toLocaleString('fr-TN', { dateStyle: 'medium', timeStyle: 'short' })
}

function SmsSubscriptionPage({ accessToken, onLogout }: SmsSubscriptionPageProps) {
  const [state, setState] = useState<SubscriptionState>({ status: 'loading' })
  const [phone, setPhone] = useState('')
  const [consent, setConsent] = useState(false)
  const [feedback, setFeedback] = useState<Feedback>(null)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [isOptingOut, setIsOptingOut] = useState(false)
  const [retryCount, setRetryCount] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    let isCurrentRequest = true
    setState({ status: 'loading' })

    getSmsSubscription(accessToken, controller.signal)
      .then((subscription) => {
        if (isCurrentRequest) {
          setState({ status: 'loaded', subscription })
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
              : 'Une erreur inattendue empêche le chargement de l’abonnement.',
          })
        }
      })

    return () => {
      isCurrentRequest = false
      controller.abort()
    }
  }, [accessToken, retryCount])

  async function handleOptIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setFeedback(null)

    const normalizedPhone = phone.trim()
    if (!/^\+[1-9]\d{7,14}$/.test(normalizedPhone)) {
      setFeedback({
        type: 'error',
        message: 'Saisissez un numéro au format E.164, par exemple +21612345678.',
      })
      return
    }
    if (!consent) {
      setFeedback({
        type: 'error',
        message: 'Votre consentement est nécessaire pour activer les alertes SMS.',
      })
      return
    }

    setIsSubmitting(true)
    try {
      const subscription = await optInToSms(normalizedPhone, accessToken)
      setState({ status: 'loaded', subscription })
      setPhone('')
      setConsent(false)
      setFeedback({
        type: 'success',
        message: 'Votre abonnement aux alertes SMS est activé.',
      })
    } catch (error) {
      setFeedback({
        type: 'error',
        message: error instanceof Error
          ? error.message
          : 'Une erreur inattendue empêche l’activation.',
      })
    } finally {
      setIsSubmitting(false)
    }
  }

  async function handleOptOut() {
    setFeedback(null)
    setIsOptingOut(true)

    try {
      await optOutOfSms(accessToken)
      setState((current) => current.status === 'loaded'
        ? {
            status: 'loaded',
            subscription: {
              ...current.subscription,
              enabled: false,
              phone_masked: null,
            },
          }
        : current)
      try {
        const subscription = await getSmsSubscription(accessToken)
        setState({ status: 'loaded', subscription })
        setFeedback({
          type: 'success',
          message: 'Votre désabonnement aux alertes SMS est enregistré.',
        })
      } catch (refreshError) {
        const message = refreshError instanceof Error
          ? refreshError.message
          : 'Une erreur inattendue empêche l’actualisation.'
        setFeedback({
          type: 'error',
          message: `Désabonnement enregistré, mais impossible d’actualiser le statut : ${message}`,
        })
      }
    } catch (error) {
      setFeedback({
        type: 'error',
        message: error instanceof Error
          ? error.message
          : 'Une erreur inattendue empêche le désabonnement.',
      })
    } finally {
      setIsOptingOut(false)
    }
  }

  const subscription = state.status === 'loaded' ? state.subscription : null
  const optedInAt = formatTimestamp(subscription?.opted_in_at ?? null)
  const optedOutAt = formatTimestamp(subscription?.opted_out_at ?? null)

  return (
    <main className="sms-page">
      <header className="topbar">
        <a className="brand" href="/" aria-label="Pluvia, accueil">
          <span className="brand-mark" aria-hidden="true">P</span>
          <span>pluvia<span className="brand-period">.</span></span>
        </a>
        <div className="topbar-right">
          <span className="user-role">citizen</span>
          <button className="logout-button" type="button" onClick={onLogout}>
            Déconnexion
          </button>
        </div>
      </header>

      <section className="page-heading" aria-labelledby="sms-title">
        <div>
          <p className="eyebrow">ESPACE CITOYEN <span>/</span> GRAND TUNIS</p>
          <h1 id="sms-title">Alertes par SMS</h1>
          <p className="page-description">
            Gérez votre abonnement aux alertes d’inondation de Pluvia.
          </p>
        </div>
      </section>

      <section className="sms-card" aria-labelledby="sms-subscription-heading">
        <div className="sms-card-heading">
          <div>
            <h2 id="sms-subscription-heading">Mon abonnement</h2>
            <p>Votre numéro reste privé et n’est jamais affiché en entier.</p>
          </div>
          {subscription && (
            <span className={`sms-status ${subscription.enabled ? 'sms-status-on' : 'sms-status-off'}`}>
              <span />
              {subscription.enabled ? 'Activé' : 'Désactivé'}
            </span>
          )}
        </div>

        {state.status === 'loading' && (
          <p className="sms-state" role="status">Chargement de votre abonnement…</p>
        )}
        {state.status === 'error' && (
          <div className="sms-state sms-error" role="alert">
            <p>{state.message}</p>
            <button type="button" onClick={() => setRetryCount((count) => count + 1)}>
              Réessayer
            </button>
          </div>
        )}
        {subscription && (
          <>
            <div className="sms-current-status">
              <p>
                <strong>Numéro associé</strong>
                <span>{subscription.phone_masked ?? 'Aucun numéro enregistré'}</span>
              </p>
              {optedInAt && <p><strong>Abonné depuis</strong><span>{optedInAt}</span></p>}
              {!subscription.enabled && optedOutAt && (
                <p><strong>Désabonné le</strong><span>{optedOutAt}</span></p>
              )}
            </div>

            <form className="sms-form" onSubmit={handleOptIn}>
              <label htmlFor="sms-phone">
                {subscription.enabled ? 'Nouveau numéro de téléphone' : 'Numéro de téléphone'}
              </label>
              <input
                autoComplete="tel"
                disabled={isSubmitting || isOptingOut}
                id="sms-phone"
                inputMode="tel"
                onChange={(event) => setPhone(event.target.value)}
                placeholder="+21612345678"
                required
                type="tel"
                value={phone}
              />
              <p className="sms-hint">
                Format international E.164, par exemple +21612345678.
              </p>

              <label className="sms-consent">
                <input
                  checked={consent}
                  onChange={(event) => setConsent(event.target.checked)}
                  disabled={isSubmitting || isOptingOut}
                  required
                  type="checkbox"
                />
                <span>J’accepte de recevoir les alertes Pluvia par SMS sur ce numéro.</span>
              </label>

              {feedback && (
                <p className={`sms-feedback sms-feedback-${feedback.type}`} role={feedback.type === 'error' ? 'alert' : 'status'}>
                  {feedback.message}
                </p>
              )}

              <div className="sms-actions">
                <button className="sms-submit" disabled={isSubmitting || isOptingOut} type="submit">
                  {isSubmitting
                    ? 'Enregistrement…'
                    : subscription.enabled
                      ? 'Mettre à jour mon numéro'
                      : 'Activer les alertes SMS'}
                </button>
                {subscription.enabled && (
                  <button
                    className="sms-opt-out"
                    disabled={isSubmitting || isOptingOut}
                    onClick={() => void handleOptOut()}
                    type="button"
                  >
                    {isOptingOut ? 'Désabonnement…' : 'Me désabonner'}
                  </button>
                )}
              </div>
            </form>

            <p className="sms-disclaimer">
              L’abonnement enregistre votre préférence. Il n’envoie pas immédiatement de SMS.
            </p>
          </>
        )}
      </section>

      <footer className="dashboard-footer">
        <span>PLUVIA <span className="footer-divider">·</span> Alertes citoyennes</span>
        <span>Votre consentement peut être retiré à tout moment.</span>
      </footer>
    </main>
  )
}

export default SmsSubscriptionPage
