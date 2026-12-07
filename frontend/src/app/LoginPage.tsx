import { useState, type FormEvent } from 'react'
import type { LoginResponse } from '../api/auth'

interface LoginPageProps {
  onLogin: (email: string, password: string) => Promise<LoginResponse>
}

function LoginPage({ onLogin }: LoginPageProps) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')
    setIsSubmitting(true)

    try {
      const session = await onLogin(email, password)
      if (session.role === 'citizen') {
        setError('Cette console est réservée aux comptes autorité et administration.')
      }
    } catch (loginError) {
      setError(
        loginError instanceof Error
          ? loginError.message
          : 'Une erreur inattendue empêche la connexion.',
      )
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <main className="login-page">
      <a className="brand login-brand" href="/" aria-label="Pluvia, accueil">
        <span className="brand-mark" aria-hidden="true">P</span>
        <span>pluvia<span className="brand-period">.</span></span>
      </a>

      <section className="login-card" aria-labelledby="login-title">
        <div className="login-icon" aria-hidden="true">
          <span />
          <span />
          <span />
        </div>
        <p className="eyebrow">CONSOLE OPÉRATEUR <span>/</span> GRAND TUNIS</p>
        <h1 id="login-title">Connexion</h1>
        <p className="login-description">
          Connectez-vous pour accéder au tableau de surveillance Pluvia.
        </p>

        <form className="login-form" onSubmit={handleSubmit}>
          <label htmlFor="email">Adresse e-mail</label>
          <input
            id="email"
            name="email"
            type="email"
            autoComplete="username"
            placeholder="nom@organisation.tn"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            required
            disabled={isSubmitting}
          />

          <label htmlFor="password">Mot de passe</label>
          <input
            id="password"
            name="password"
            type="password"
            autoComplete="current-password"
            placeholder="Votre mot de passe"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            required
            disabled={isSubmitting}
          />

          {error && <p className="login-error" role="alert">{error}</p>}

          <button className="login-submit" type="submit" disabled={isSubmitting}>
            {isSubmitting ? 'Connexion en cours…' : 'Se connecter'}
            {!isSubmitting && <span aria-hidden="true">→</span>}
          </button>
        </form>

        <p className="login-access-note">
          Accès réservé aux comptes autorité et administration.
        </p>
      </section>

      <footer className="login-footer">
        PLUVIA <span>·</span> Surveillance des risques d’inondation
      </footer>
    </main>
  )
}

export default LoginPage
