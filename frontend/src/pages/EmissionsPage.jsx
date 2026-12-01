import { useState } from 'react'
import { api, ApiError } from '../services/api'

const bandClass = {
  Excellent: 'ok',
  Alert: 'warn',
  Dangerous: 'warn',
  Critical: 'warn',
}

const INDUSTRIES = [
  { value: 'manufacturing', label: 'Manufacturing' },
  { value: 'agriculture', label: 'Agriculture' },
  { value: 'logistics', label: 'Logistics & Transport' },
  { value: 'energy', label: 'Energy & Power' },
  { value: 'textiles', label: 'Textiles' },
  { value: 'food_processing', label: 'Food Processing' },
]

const SIZES = [
  { value: 'small', label: 'Small (< 50 employees)' },
  { value: 'medium', label: 'Medium (50–250 employees)' },
  { value: 'large', label: 'Large (250+ employees)' },
]

const LOCATIONS = [
  { value: 'punjab', label: 'Punjab' },
  { value: 'sindh', label: 'Sindh' },
  { value: 'kpk', label: 'Khyber Pakhtunkhwa (KPK)' },
  { value: 'balochistan', label: 'Balochistan' },
  { value: 'islamabad', label: 'Islamabad (ICT)' },
]

const TRENDS = [
  { value: 'decreasing', label: 'Decreasing (Improving)' },
  { value: 'stable', label: 'Stable (No Change)' },
  { value: 'increasing', label: 'Increasing (Worsening)' },
]

export default function EmissionsPage() {
  const [sharedPred, setSharedPred] = useState(null)
  const [sharedFraud, setSharedFraud] = useState(null)

  return (
    <div className="stack">
      <section className="card">
        <h1>Emissions &amp; AI Models</h1>
        <p className="muted">
          Enter your facility&apos;s operational metrics with clear measurement units below to run
          the three AI models: <strong>Emission Prediction</strong>,{' '}
          <strong>Risk Scoring (with SHAP)</strong>, and{' '}
          <strong>Fraud &amp; Double-Counting Detection</strong>.
        </p>
      </section>

      <div className="grid grid-2">
        <EmissionPredictionCard onPredicted={setSharedPred} />
        <RiskScoreCard sharedPred={sharedPred} sharedFraud={sharedFraud} />
      </div>
      <FraudCheckCard sharedPred={sharedPred} onChecked={setSharedFraud} />
    </div>
  )
}

function useModelCall(fn, onSuccess) {
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  const run = async (payload) => {
    setLoading(true)
    setError('')
    setResult(null)
    try {
      const res = await fn(payload)
      setResult(res)
      if (onSuccess) onSuccess(res, payload)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Request failed')
    } finally {
      setLoading(false)
    }
  }

  return { result, error, loading, run }
}

function EmissionPredictionCard({ onPredicted }) {
  const { result, error, loading, run } = useModelCall(api.predictEmission, (res, payload) => {
    onPredicted({ ...payload, predicted_emissions: res.predicted_emissions })
  })

  const [form, setForm] = useState({
    industry_type: 'manufacturing',
    organization_size: 'medium',
    location: 'punjab',
    year: 2026,
    fuel_consumption: 1200,
    electricity_usage: 8000,
    renewable_energy_percentage: 24,
    production_volume: 5000,
    fleet_size: 12,
    machine_hours: 400,
    historical_emissions: 900,
  })

  const set = (key) => (e) =>
    setForm((f) => ({ ...f, [key]: e.target.type === 'number' ? Number(e.target.value) : e.target.value }))

  return (
    <div className="card">
      <h2>1. Emission Prediction</h2>
      <p className="muted" style={{ fontSize: '0.88rem', marginBottom: '0.75rem' }}>
        Estimates total CO₂ equivalent emissions (<strong>tCO₂e</strong>) from operational activity.
      </p>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          run(form)
        }}
      >
        <SelectField label="Industry Sector" value={form.industry_type} options={INDUSTRIES} onChange={set('industry_type')} />
        <SelectField label="Organization Size" value={form.organization_size} options={SIZES} onChange={set('organization_size')} />
        <SelectField label="Province / Region" value={form.location} options={LOCATIONS} onChange={set('location')} />
        <NumberField
          label="Reporting Year (YYYY)"
          hint="e.g., 2026"
          min={2000}
          max={2100}
          value={form.year}
          onChange={set('year')}
        />
        <NumberField
          label="Fuel Consumption (Liters / month)"
          hint="Diesel / Petrol / Furnace oil in Liters (e.g., 1200)"
          min={0}
          value={form.fuel_consumption}
          onChange={set('fuel_consumption')}
        />
        <NumberField
          label="Electricity Usage (kWh / month)"
          hint="Grid + renewable electricity in kilowatt-hours (e.g., 8000)"
          min={0}
          value={form.electricity_usage}
          onChange={set('electricity_usage')}
        />
        <NumberField
          label="Renewable Energy Share (%)"
          hint="Solar / wind share from 0 to 100% (e.g., 24)"
          min={0}
          max={100}
          value={form.renewable_energy_percentage}
          onChange={set('renewable_energy_percentage')}
        />
        <NumberField
          label="Production Volume (Metric Tons / month)"
          hint="Total goods produced in tons (e.g., 5000)"
          min={0}
          value={form.production_volume}
          onChange={set('production_volume')}
        />
        <NumberField
          label="Fleet Size (Number of Vehicles)"
          hint="Active company trucks / cars (e.g., 12)"
          min={0}
          value={form.fleet_size}
          onChange={set('fleet_size')}
        />
        <NumberField
          label="Machine Operating Hours (Hours / month)"
          hint="Total active machinery runtime in hours (e.g., 400)"
          min={0}
          value={form.machine_hours}
          onChange={set('machine_hours')}
        />
        <NumberField
          label="Historical Emissions (tCO₂e — previous period)"
          hint="Past baseline CO₂ emissions in metric tons (e.g., 900)"
          min={0}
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
          <dd className="ok">
            {result.predicted_emissions.toFixed(2)} {result.unit || 'tCO2e'}
          </dd>
          <dt>Model used</dt>
          <dd className="mono">{result.model_used}</dd>
        </dl>
      )}
    </div>
  )
}

function RiskScoreCard({ sharedPred, sharedFraud }) {
  const { result, error, loading, run } = useModelCall(api.getRiskScore)
  const [form, setForm] = useState({
    industry_type: 'manufacturing',
    organization_size: 'medium',
    location: 'punjab',
    emission_trend: 'increasing',
    fuel_consumption: 1200,
    electricity_usage: 8000,
    renewable_energy_percentage: 15,
    predicted_emissions: 900,
    fraud_flag: 0,
    anomaly_score: 0.05,
    challenge_completion_rate: 60,
    behavior_score: 70,
    penalty_history: 0,
    carbon_credits_owned: 40,
  })

  const set = (key) => (e) =>
    setForm((f) => ({ ...f, [key]: e.target.type === 'number' ? Number(e.target.value) : e.target.value }))

  const fillFromLatest = () => {
    setForm((f) => ({
      ...f,
      ...(sharedPred
        ? {
            industry_type: sharedPred.industry_type,
            organization_size: sharedPred.organization_size,
            location: sharedPred.location,
            fuel_consumption: sharedPred.fuel_consumption,
            electricity_usage: sharedPred.electricity_usage,
            renewable_energy_percentage: sharedPred.renewable_energy_percentage,
            predicted_emissions: Number(sharedPred.predicted_emissions.toFixed(2)),
          }
        : {}),
      ...(sharedFraud
        ? {
            fraud_flag: sharedFraud.is_anomaly ? 1 : 0,
            anomaly_score: Number(Math.max(-1, Math.min(1, sharedFraud.anomaly_score)).toFixed(3)),
          }
        : {}),
    }))
  }

  const shap = result?.shap_explainability

  return (
    <div className="card">
      <h2>2. Emission Risk Score (0–100)</h2>
      <p className="muted" style={{ fontSize: '0.88rem', marginBottom: '0.5rem' }}>
        Combines operational emissions, fraud signals, and behavior compliance with SHAP explainability.
      </p>
      {(sharedPred || sharedFraud) && (
        <button
          type="button"
          className="btn"
          style={{ marginBottom: '0.75rem' }}
          onClick={fillFromLatest}
        >
          Auto-fill from latest Prediction &amp; Fraud results
        </button>
      )}
      <form
        onSubmit={(e) => {
          e.preventDefault()
          run(form)
        }}
      >
        <SelectField label="Industry Sector" value={form.industry_type} options={INDUSTRIES} onChange={set('industry_type')} />
        <SelectField label="Organization Size" value={form.organization_size} options={SIZES} onChange={set('organization_size')} />
        <SelectField label="Province / Region" value={form.location} options={LOCATIONS} onChange={set('location')} />
        <SelectField label="Emission Trend" value={form.emission_trend} options={TRENDS} onChange={set('emission_trend')} />
        <NumberField
          label="Fuel Consumption (Liters / month)"
          hint="Diesel / Petrol in Liters (e.g., 1200)"
          min={0}
          value={form.fuel_consumption}
          onChange={set('fuel_consumption')}
        />
        <NumberField
          label="Electricity Usage (kWh / month)"
          hint="Electricity consumed in kWh (e.g., 8000)"
          min={0}
          value={form.electricity_usage}
          onChange={set('electricity_usage')}
        />
        <NumberField
          label="Renewable Energy Share (%)"
          hint="0 to 100% (e.g., 15)"
          min={0}
          max={100}
          value={form.renewable_energy_percentage}
          onChange={set('renewable_energy_percentage')}
        />
        <NumberField
          label="Predicted Emissions (tCO₂e)"
          hint="Output from Model 1 in metric tons CO₂e (e.g., 900)"
          min={0}
          value={form.predicted_emissions}
          onChange={set('predicted_emissions')}
        />
        <SelectField
          label="Fraud / Anomaly Flag"
          value={String(form.fraud_flag)}
          options={[
            { value: '0', label: '0 — Normal (No anomaly detected)' },
            { value: '1', label: '1 — Flagged (Anomaly / Double-counting)' },
          ]}
          onChange={(e) => setForm((f) => ({ ...f, fraud_flag: Number(e.target.value) }))}
        />
        <NumberField
          label="Anomaly Score (-1.0 to +1.0)"
          hint="From Model 2: negative = anomalous, positive = normal (e.g., 0.05)"
          min={-1}
          max={1}
          value={form.anomaly_score}
          onChange={set('anomaly_score')}
        />
        <NumberField
          label="Challenge Completion Rate (%)"
          hint="Percentage of assigned challenges finished, 0–100% (e.g., 60)"
          min={0}
          max={100}
          value={form.challenge_completion_rate}
          onChange={set('challenge_completion_rate')}
        />
        <NumberField
          label="Behavior Compliance Score (0–100)"
          hint="Overall sustainability behavior index, 0–100 (e.g., 70)"
          min={0}
          max={100}
          value={form.behavior_score}
          onChange={set('behavior_score')}
        />
        <NumberField
          label="Past Penalty Count (Number of penalties)"
          hint="Total previous compliance penalties, e.g., 0, 1, 2"
          min={0}
          value={form.penalty_history}
          onChange={set('penalty_history')}
        />
        <NumberField
          label="Carbon Credits Owned (CCR)"
          hint="Current wallet balance in CCR tokens (e.g., 40)"
          min={0}
          value={form.carbon_credits_owned}
          onChange={set('carbon_credits_owned')}
        />
        <button className="btn btn-primary" type="submit" disabled={loading}>
          {loading ? 'Scoring…' : 'Compute risk score'}
        </button>
      </form>
      {error && <p className="warn">{error}</p>}
      {result && (
        <>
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
                <dd className="ok">+{result.reward_credits} CCR</dd>
              </>
            )}
            {result.penalty_credits != null && (
              <>
                <dt>Penalty credits</dt>
                <dd className="warn">-{result.penalty_credits} CCR</dd>
              </>
            )}
          </dl>

          {shap && shap.top_factors && shap.top_factors.length > 0 && (
            <div style={{ marginTop: '1rem', paddingTop: '0.75rem', borderTop: '1px solid #e2e8f0' }}>
              <h3>SHAP Explainability ({shap.method})</h3>
              <p className="muted" style={{ fontSize: '0.9rem' }}>
                {shap.summary} (Base score: {shap.base_value})
              </p>
              <dl className="kv">
                {shap.top_factors.map((f) => (
                  <div key={f.feature} style={{ display: 'contents' }}>
                    <dt>{f.feature}</dt>
                    <dd className={f.shap_value > 0 ? 'warn' : 'ok'}>
                      {f.shap_value > 0 ? `+${f.shap_value}` : f.shap_value} ({f.impact.replace('_', ' ')})
                    </dd>
                  </div>
                ))}
              </dl>
            </div>
          )}
        </>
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
    <div style={{ marginTop: '0.75rem' }}>
      <button className="btn btn-primary" type="button" onClick={apply}>
        Execute reward / grace / penalty
      </button>
      {msg && <p className="muted">{msg}</p>}
    </div>
  )
}

function FraudCheckCard({ sharedPred, onChecked }) {
  const { result, error, loading, run } = useModelCall(api.checkFraud, (res) => {
    onChecked(res)
  })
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
      <h2>3. Fraud / Anomaly &amp; Double-Counting Check</h2>
      <p className="muted" style={{ fontSize: '0.88rem', marginBottom: '0.5rem' }}>
        Compares AI-predicted emissions against self-reported emissions and checks for duplicate claims.
      </p>
      {sharedPred && (
        <button
          type="button"
          className="btn"
          style={{ marginBottom: '0.75rem' }}
          onClick={() =>
            setForm((f) => ({
              ...f,
              predicted_emissions: Number(sharedPred.predicted_emissions.toFixed(2)),
            }))
          }
        >
          Use latest Predicted Emissions ({sharedPred.predicted_emissions.toFixed(2)} tCO₂e)
        </button>
      )}
      <form
        className="grid grid-2"
        onSubmit={(e) => {
          e.preventDefault()
          run(form)
        }}
      >
        <NumberField
          label="AI Predicted Emissions (tCO₂e)"
          hint="Expected CO₂e from Model 1 (e.g., 900)"
          min={0}
          value={form.predicted_emissions}
          onChange={set('predicted_emissions')}
        />
        <NumberField
          label="Self-Reported Emissions (tCO₂e)"
          hint="Claimed CO₂e submitted by organization (e.g., 1400)"
          min={0}
          value={form.reported_emissions}
          onChange={set('reported_emissions')}
        />
        <NumberField
          label="Carbon Credits Owned (CCR)"
          hint="Current CCR token balance (e.g., 40)"
          min={0}
          value={form.carbon_credits_owned}
          onChange={set('carbon_credits_owned')}
        />
        <NumberField
          label="Credits Bought (CCR / month)"
          hint="Total CCR purchased recently (e.g., 10)"
          min={0}
          value={form.credits_bought}
          onChange={set('credits_bought')}
        />
        <NumberField
          label="Credits Sold (CCR / month)"
          hint="Total CCR sold recently (e.g., 2)"
          min={0}
          value={form.credits_sold}
          onChange={set('credits_sold')}
        />
        <NumberField
          label="Transaction Frequency (Trades / month)"
          hint="Number of marketplace trades this month (e.g., 5)"
          min={0}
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
          <dt>Status</dt>
          <dd className={result.is_anomaly ? 'warn' : 'ok'}>{result.detection_status}</dd>
          <dt>Anomaly?</dt>
          <dd className={result.is_anomaly ? 'warn' : 'ok'}>{result.is_anomaly ? 'Yes' : 'No'}</dd>
          <dt>Double counting?</dt>
          <dd className={result.double_counting_detected ? 'warn' : 'ok'}>
            {result.double_counting_detected ? 'Detected' : 'None'}
          </dd>
          {result.double_counting_reason && (
            <>
              <dt>Double-counting alert</dt>
              <dd className="warn">{result.double_counting_reason}</dd>
            </>
          )}
          <dt>Anomaly score</dt>
          <dd>{result.anomaly_score.toFixed(3)}</dd>
          <dt>Emission difference</dt>
          <dd>{result.emission_difference.toFixed(2)} tCO₂e</dd>
          <dt>Difference %</dt>
          <dd>{result.emission_difference_percentage.toFixed(1)}%</dd>
        </dl>
      )}
    </div>
  )
}

function SelectField({ label, value, options, onChange }) {
  return (
    <label>
      {label}
      <select value={value} onChange={onChange}>
        {options.map((opt) => (
          <option key={opt.value} value={opt.value}>
            {opt.label}
          </option>
        ))}
      </select>
    </label>
  )
}

function NumberField({ label, hint, value, onChange, min, max }) {
  return (
    <label>
      {label}
      <input
        type="number"
        value={value}
        onChange={onChange}
        step="any"
        min={min}
        max={max}
        required
      />
      {hint && (
        <span className="muted" style={{ display: 'block', fontSize: '0.78rem', marginTop: '0.2rem' }}>
          {hint}
        </span>
      )}
    </label>
  )
}