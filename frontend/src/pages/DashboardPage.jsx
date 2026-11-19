import { useEffect, useState } from 'react'
import { useAuth } from '../context/AuthContext'
import { api } from '../services/api'

export default function DashboardPage() {
  const { user } = useAuth()
  const [database, setDatabase] = useState(null)
  const [status, setStatus] = useState('loading')
  const [latest, setLatest] = useState(null)
  const [credits, setCredits] = useState(null)

  useEffect(() => {
    api.latestEmissions().then(setLatest).catch(() => {})
    api.creditsSummary().then(setCredits).catch(() => {})
  }, [])

  useEffect(() => {
    let cancelled = false
    api
      .databaseHealth()
      .then((data) => {
        if (!cancelled) {
          setDatabase(data)
          setStatus('ready')
        }
      })
      .catch(() => !cancelled && setStatus('error'))
    return () => {
      cancelled = true
    }
  }, [])

  const databaseLabel =
    status === 'loading' ? 'Checking…' : database?.reachable ? 'Connected' : 'Unavailable'

  return (
    <div className="stack">
      <section className="card">
        <h1>Welcome, {user?.full_name || user?.email}</h1>
        <p className="muted">
          Authenticated dashboard for the AI-Powered Blockchain-Based Carbon Credit Management System.
        </p>
      </section>

      <section className="grid">
        <Metric
          label="Reported / historical emissions"
          value={latest?.prediction ? latest.prediction.input.historical_emissions : '—'}
          hint="From your latest prediction input"
        />
        <Metric
          label="Predicted emissions"
          value={latest?.prediction ? latest.prediction.result.predicted_emissions.toFixed(1) : '—'}
          hint="Emission Prediction Model"
        />
        <Metric
          label="Risk score"
          value={latest?.risk ? `${latest.risk.result.risk_score.toFixed(1)} (${latest.risk.result.band})` : '—'}
          hint="Human Behavior & Risk Scoring Model"
        />
        <Metric
          label="Carbon credits"
          value={credits ? credits.balance.toFixed(2) : '—'}
          hint="CCR balance"
        />
      </section>

      <section className="grid">
        <div className="card">
          <h2>Backend status</h2>
          <dl className="kv">
            <dt>API</dt>
            <dd className="ok">Online</dd>
            <dt>Database</dt>
            <dd className={database?.reachable ? 'ok' : 'warn'}>{databaseLabel}</dd>
            <dt>Provider</dt>
            <dd>{database?.database || 'supabase-postgrest'}</dd>
          </dl>
        </div>

        <div className="card">
          <h2>Session</h2>
          <dl className="kv">
            <dt>User ID</dt>
            <dd className="mono">{user?.id}</dd>
            <dt>Email</dt>
            <dd>{user?.email}</dd>
            <dt>Role</dt>
            <dd>{user?.role || 'user'}</dd>
          </dl>
        </div>
      </section>

      <section className="card">
        <h2>Modules</h2>
        <p className="muted">
          Emissions &amp; AI models, blockchain credits, marketplace, challenges, certificates,
          reports and the assistant are available from the navigation bar.
        </p>
      </section>
    </div>
  )
}

function Metric({ label, value, hint }) {
  return (
    <div className="card metric">
      <span className="muted">{label}</span>
      <strong>{value}</strong>
      <small className="muted">{hint}</small>
    </div>
  )
}
