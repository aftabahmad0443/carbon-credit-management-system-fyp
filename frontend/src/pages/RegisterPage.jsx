import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../services/api'
import { useAuth } from '../context/AuthContext'

export default function RegisterPage() {
  const { login } = useAuth()
  const navigate = useNavigate()
  const [form, setForm] = useState({
    organization: '',
    registration_number: '',
    industry_type: 'manufacturing',
    organization_size: 'medium',
    province: 'punjab',
    district: '',
    full_name: '',
    phone: '',
    email: '',
    password: '',
  })
  const [error, setError] = useState('')
  const [assignedId, setAssignedId] = useState('')
  const [notice, setNotice] = useState('')
  const [submitting, setSubmitting] = useState(false)

  const onChange = (event) => setForm({ ...form, [event.target.name]: event.target.value })

  const onSubmit = async (event) => {
    event.preventDefault()
    setError('')
    setNotice('')
    setAssignedId('')
    setSubmitting(true)
    try {
      const data = await api.signup({
        email: form.email.trim(),
        password: form.password,
        full_name: form.full_name.trim(),
        organization: form.organization.trim(),
        registration_number: form.registration_number.trim(),
        industry_type: form.industry_type,
        organization_size: form.organization_size,
        province: form.province,
        district: form.district.trim(),
        phone: form.phone.trim(),
      })
      const companyId = data?.user?.company_id || ''
      setAssignedId(companyId)

      if (data.needs_email_confirmation) {
        setNotice(
          `Company registered! Your unique Platform ID is ${companyId}. Check your email to confirm your address, then sign in.`
        )
      } else {
        await login(form.email.trim(), form.password)
        setTimeout(() => {
          navigate('/dashboard', { replace: true })
        }, 1800)
      }
    } catch (err) {
      setError(err.message || 'Registration failed')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="auth-page">
      <form className="card auth-card" style={{ maxWidth: '560px', width: '100%' }} onSubmit={onSubmit}>
        <h1>Register Organization</h1>
        <p className="muted">
          Create a unique company profile. The platform automatically assigns a unique{' '}
          <strong>Organization ID (ORG-YYYY-XXXXXX)</strong> upon registration.
        </p>

        {error && <div className="alert alert-error" role="alert">{error}</div>}
        {assignedId && !notice && (
          <div className="alert alert-info" role="status">
            Company Registered! Assigned Platform ID: <strong>{assignedId}</strong> — Redirecting to Dashboard…
          </div>
        )}
        {notice && <div className="alert alert-info" role="status">{notice}</div>}

        <label htmlFor="organization">Company / Organization Name *</label>
        <input
          id="organization"
          name="organization"
          type="text"
          placeholder="e.g., Attock Green Manufacturing Ltd."
          required
          value={form.organization}
          onChange={onChange}
        />

        <label htmlFor="registration_number">Company Registration / NTN Number *</label>
        <input
          id="registration_number"
          name="registration_number"
          type="text"
          placeholder="e.g., NTN-4589210-7 (must be unique)"
          required
          value={form.registration_number}
          onChange={onChange}
        />

        <div className="grid grid-2">
          <div>
            <label htmlFor="industry_type">Industry Sector *</label>
            <select id="industry_type" name="industry_type" value={form.industry_type} onChange={onChange}>
              <option value="manufacturing">Manufacturing</option>
              <option value="agriculture">Agriculture</option>
              <option value="logistics">Logistics &amp; Transport</option>
              <option value="energy">Energy &amp; Power</option>
              <option value="textiles">Textiles</option>
              <option value="food_processing">Food Processing</option>
            </select>
          </div>

          <div>
            <label htmlFor="organization_size">Organization Size *</label>
            <select id="organization_size" name="organization_size" value={form.organization_size} onChange={onChange}>
              <option value="small">Small (&lt; 50 employees)</option>
              <option value="medium">Medium (50–250 employees)</option>
              <option value="large">Large (250+ employees)</option>
            </select>
          </div>
        </div>

        <div className="grid grid-2">
          <div>
            <label htmlFor="province">Province / Region *</label>
            <select id="province" name="province" value={form.province} onChange={onChange}>
              <option value="punjab">Punjab</option>
              <option value="sindh">Sindh</option>
              <option value="kpk">Khyber Pakhtunkhwa (KPK)</option>
              <option value="balochistan">Balochistan</option>
              <option value="islamabad">Islamabad (ICT)</option>
            </select>
          </div>

          <div>
            <label htmlFor="district">City / District *</label>
            <input
              id="district"
              name="district"
              type="text"
              placeholder="e.g., Attock / Rawalpindi"
              required
              value={form.district}
              onChange={onChange}
            />
          </div>
        </div>

        <div className="grid grid-2">
          <div>
            <label htmlFor="full_name">Authorized Representative Name *</label>
            <input
              id="full_name"
              name="full_name"
              type="text"
              autoComplete="name"
              placeholder="e.g., Aftab Ahmad"
              required
              value={form.full_name}
              onChange={onChange}
            />
          </div>

          <div>
            <label htmlFor="phone">Official Phone *</label>
            <input
              id="phone"
              name="phone"
              type="text"
              placeholder="e.g., +92-300-1234567"
              required
              value={form.phone}
              onChange={onChange}
            />
          </div>
        </div>

        <label htmlFor="email">Official Work Email *</label>
        <input
          id="email"
          name="email"
          type="email"
          autoComplete="email"
          placeholder="compliance@company.com"
          required
          value={form.email}
          onChange={onChange}
        />

        <label htmlFor="password">Password *</label>
        <input
          id="password"
          name="password"
          type="password"
          autoComplete="new-password"
          required
          minLength={8}
          value={form.password}
          onChange={onChange}
        />
        <small className="muted">At least 8 characters, including a letter and a digit.</small>

        <button className="btn btn-primary" type="submit" disabled={submitting} style={{ marginTop: '0.75rem' }}>
          {submitting ? 'Registering Company…' : 'Register Company'}
        </button>

        <p className="muted">
          Already registered? <Link to="/login">Sign in</Link>
        </p>
      </form>
    </div>
  )
}