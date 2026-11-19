import { useState } from 'react'
import { api, ApiError } from '../services/api'

const bandClass = {
  Excellent: 'ok',
  Alert: 'warn',
  Dangerous: 'warn',
  Critical: 'warn',
}

export default function EmissionsPage() {
  return (
    <div className="stack">
      <section className="card">
        <h1>Emissions & AI Models</h1>
        <p className="muted">
          Calls the three trained models directly (Emission Prediction, Fraud/Anomaly
          Detection, Human Behavior Change &amp; Risk Scoring). If a model file has not been
          placed in <code>backend/app/ml_models/</code> yet, the matching card shows a
          "model not loaded" message instead of failing silently.
        </p>
      </section>

      <div className="grid grid-2">
        <EmissionPredictionCard />
        <RiskScoreCard />
      </div>
      <FraudCheckCard />
    </div>
  )
}

function useModelCall(fn) {
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  const run = async (payload) => {
    setLoading(true)
    setError('')
    setResult(null)
    try {
      setResult(await fn(payload))
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Request failed')
    } finally {
      setLoading(false)
    }
  }

  return { result, error, loading, run }
}

function EmissionPredictionCard() {
  const { result, error, loading, run } = useModelCall(api.predictEmission)
  const [form, setForm] = useState({
    industry_type: 'manufacturing',
    organization_size: 'medium',
    location: 'Punjab',
    year: 2026,
    fuel_consumption: 1200,
    electricity_usage: 8000,
    renewable_energy_percentage: 15,
    production_volume: 5000,
    fleet_size: 12,
    machine_hours: 400,
    historical_emissions: 900,
  })

  const set = (key) => (e) =>
    setForm((f) => ({ ...f, [key]: e.target.type === 'number' ? Number(e.target.value) : e.target.value }))

  return (
    <div className="card">
      <h2>Emission Prediction</h2>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          run(form)
        }}
      >
        <TextField label="Industry type" value={form.industry_type} onChange={set('industry_type')} />
        <TextField label="Organization size" value={form.organization_size} onChange={set('organization_size')} />
        <TextField label="Location" value={form.location} onChange={set('location')} />
        <NumberField label="Year" value={form.year} onChange={set('year')} />
        <NumberField label="Fuel consumption" value={form.fuel_consumption} onChange={set('fuel_consumption')} />
        <NumberField label="Electricity usage" value={form.electricity_usage} onChange={set('electricity_usage')} />
        <NumberField
          label="Renewable energy %"
          value={form.renewable_energy_percentage}
          onChange={set('renewable_energy_percentage')}
        />
        <NumberField label="Production volume" value={form.production_volume} onChange={set('production_volume')} />
        <NumberField label="Fleet size" value={form.fleet_size} onChange={set('fleet_size')} />
        <NumberField label="Machine hours" value={form.machine_hours} onChange={set('machine_hours')} />
        <NumberField
          label="Historical emissions"
          value={form.historical_emissions}
          onChange={set('historical_emissions')}
        />
        <button className="btn btn-primary" type="submit" disabled={loading}>
          {loading ? 'Predicting…' : 'Predict emissions'}
        </button>
      </form>
      {error && <p className="warn">{error}</p>}
      {result && (
        <dl className="kv">
          <dt>Predicted emissions</dt>
          <dd className="ok">{result.predicted_emissions.toFixed(2)}</dd>
          <dt>Model used</dt>
          <dd className="mono">{result.model_used}</dd>
        </dl>
      )}
    </div>
  )
}

function RiskScoreCard() {
  const { result, error, loading, run } = useModelCall(api.getRiskScore)
  const [form, setForm] = useState({
    industry_type: 'manufacturing',
    organization_size: 'medium',
    location: 'Punjab',
    emission_trend: 'increasing',
    fuel_consumption: 1200,
    electricity_usage: 8000,
    renewable_energy_percentage: 15,
    predicted_emissions: 900,
    fraud_flag: 0,
    anomaly_score: 0,
    challenge_completion_rate: 60,
    behavior_score: 70,
    penalty_history: 0,
    carbon_credits_owned: 40,
  })

  const set = (key) => (e) =>
    setForm((f) => ({ ...f, [key]: e.target.type === 'number' ? Number(e.target.value) : e.target.value }))

  return (
    <div className="card">
      <h2>Emission Risk Score</h2>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          run(form)
        }}
      >
        <TextField label="Industry type" value={form.industry_type} onChange={set('industry_type')} />
        <TextField label="Organization size" value={form.organization_size} onChange={set('organization_size')} />
        <TextField label="Location" value={form.location} onChange={set('location')} />
        <TextField label="Emission trend" value={form.emission_trend} onChange={set('emission_trend')} />
        <NumberField label="Fuel consumption" value={form.fuel_consumption} onChange={set('fuel_consumption')} />
        <NumberField label="Electricity usage" value={form.electricity_usage} onChange={set('electricity_usage')} />
        <NumberField
          label="Renewable energy %"
          value={form.renewable_energy_percentage}
          onChange={set('renewable_energy_percentage')}
        />
        <NumberField
          label="Predicted emissions"
          value={form.predicted_emissions}
          onChange={set('predicted_emissions')}
        />
        <NumberField label="Fraud flag (0/1)" value={form.fraud_flag} onChange={set('fraud_flag')} />
        <NumberField label="Anomaly score" value={form.anomaly_score} onChange={set('anomaly_score')} />
        <NumberField
          label="Challenge completion %"
          value={form.challenge_completion_rate}
          onChange={set('challenge_completion_rate')}
        />
        <NumberField label="Behavior score" value={form.behavior_score} onChange={set('behavior_score')} />
        <NumberField label="Penalty history" value={form.penalty_history} onChange={set('penalty_history')} />
        <NumberField
          label="Carbon credits owned"
          value={form.carbon_credits_owned}
          onChange={set('carbon_credits_owned')}
        />
        <button className="btn btn-primary" type="submit" disabled={loading}>
          {loading ? 'Scoring…' : 'Compute risk score'}
        </button>
      </form>
      {error && <p className="warn">{error}</p>}
      {result && (
        <dl className="kv">
          <dt>Risk score</dt>
          <dd>{result.risk_score.toFixed(1)} / 100</dd>
          <dt>Band</dt>
          <dd className={bandClass[result.band] || ''}>{result.band}</dd>
          <dt>Decision</dt>
          <dd>{result.decision}</dd>
          {result.grace_period_days != null && (
            <>
              <dt>Grace period</dt>
              <dd>{result.grace_period_days} days</dd>
            </>
          )}
          {result.reward_credits != null && (
            <>
              <dt>Reward credits</dt>
              <dd className="ok">+{result.reward_credits}</dd>
            </>
          )}
          {result.penalty_credits != null && (
            <>
              <dt>Penalty credits</dt>
              <dd className="warn">-{result.penalty_credits}</dd>
            </>
          )}
        </dl>
      )}
      {result && <ApplyOutcome band={result.band} score={result.risk_score} />}
    </div>
  )
}

function ApplyOutcome({ band, score }) {
  const [msg, setMsg] = useState('')
  const apply = async () => {
    try {
      const r = await api.applyOutcome(band, score)
      setMsg(`Applied: ${r.action}${r.note ? ' (' + r.note + ')' : ''}`)
    } catch (e) {
      setMsg(e.message)
    }
  }
  return (
    <div>
      <button className="btn btn-primary" type="button" onClick={apply}>
        Execute reward / grace / penalty
      </button>
      {msg && <p className="muted">{msg}</p>}
    </div>
  )
}

function FraudCheckCard() {
  const { result, error, loading, run } = useModelCall(api.checkFraud)
  const [form, setForm] = useState({
    predicted_emissions: 900,
    reported_emissions: 1400,
    carbon_credits_owned: 40,
    credits_bought: 10,
    credits_sold: 2,
    transaction_frequency: 5,
  })

  const set = (key) => (e) => setForm((f) => ({ ...f, [key]: Number(e.target.value) }))

  return (
    <div className="card">
      <h2>Fraud / Anomaly Check</h2>
      <form
        className="grid grid-2"
        onSubmit={(e) => {
          e.preventDefault()
          run(form)
        }}
      >
        <NumberField
          label="Predicted emissions"
          value={form.predicted_emissions}
          onChange={set('predicted_emissions')}
        />
        <NumberField label="Reported emissions" value={form.reported_emissions} onChange={set('reported_emissions')} />
        <NumberField
          label="Carbon credits owned"
          value={form.carbon_credits_owned}
          onChange={set('carbon_credits_owned')}
        />
        <NumberField label="Credits bought" value={form.credits_bought} onChange={set('credits_bought')} />
        <NumberField label="Credits sold" value={form.credits_sold} onChange={set('credits_sold')} />
        <NumberField
          label="Transaction frequency"
          value={form.transaction_frequency}
          onChange={set('transaction_frequency')}
        />
        <button className="btn btn-primary" type="submit" disabled={loading}>
          {loading ? 'Checking…' : 'Run fraud check'}
        </button>
      </form>
      {error && <p className="warn">{error}</p>}
      {result && (
        <dl className="kv">
          <dt>Anomaly?</dt>
          <dd className={result.is_anomaly ? 'warn' : 'ok'}>{result.is_anomaly ? 'Yes' : 'No'}</dd>
          <dt>Anomaly score</dt>
          <dd>{result.anomaly_score.toFixed(3)}</dd>
          <dt>Emission difference</dt>
          <dd>{result.emission_difference.toFixed(2)}</dd>
          <dt>Difference %</dt>
          <dd>{result.emission_difference_percentage.toFixed(1)}%</dd>
        </dl>
      )}
    </div>
  )
}

function TextField({ label, value, onChange }) {
  return (
    <label>
      {label}
      <input type="text" value={value} onChange={onChange} required />
    </label>
  )
}

function NumberField({ label, value, onChange }) {
  return (
    <label>
      {label}
      <input type="number" value={value} onChange={onChange} step="any" required />
    </label>
  )
}
