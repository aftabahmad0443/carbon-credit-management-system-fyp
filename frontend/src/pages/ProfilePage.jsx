import { useEffect, useState } from 'react'
import { useAuth } from '../context/AuthContext'
import { api } from '../services/api'

const FIELDS = [
  { name: 'full_name', label: 'Full name' },
  { name: 'phone', label: 'Phone' },
  { name: 'district', label: 'District' },
  { name: 'province', label: 'Province' },
  { name: 'organization', label: 'Organization' },
]

export default function ProfilePage() {
  const { user, refreshProfile } = useAuth()
  const [form, setForm] = useState({})
  const [status, setStatus] = useState({ type: '', message: '' })
  const [passwords, setPasswords] = useState({ current: '', next: '' })
  const [savingProfile, setSavingProfile] = useState(false)
  const [savingPassword, setSavingPassword] = useState(false)

  useEffect(() => {
    if (user) {
      setForm(Object.fromEntries(FIELDS.map((field) => [field.name, user[field.name] || ''])))
    }
  }, [user])

  const saveProfile = async (event) => {
    event.preventDefault()
    setSavingProfile(true)
    setStatus({ type: '', message: '' })
    try {
      await api.updateProfile(form)
      await refreshProfile()
      setStatus({ type: 'ok', message: 'Profile updated.' })
    } catch (err) {
      setStatus({ type: 'error', message: err.message })
    } finally {
      setSavingProfile(false)
    }
  }

  const savePassword = async (event) => {
    event.preventDefault()
    setSavingPassword(true)
    setStatus({ type: '', message: '' })
    try {
      await api.changePassword(passwords.current, passwords.next)
      setPasswords({ current: '', next: '' })
      setStatus({ type: 'ok', message: 'Password updated.' })
    } catch (err) {
      setStatus({ type: 'error', message: err.message })
    } finally {
      setSavingPassword(false)
    }
  }

  return (
    <div className="grid grid-2">
      <form className="card" onSubmit={saveProfile}>
        <h1>Profile</h1>
        <p className="muted">Signed in as {user?.email}</p>

        {status.message && (
          <div className={status.type === 'ok' ? 'alert alert-info' : 'alert alert-error'} role="status">
            {status.message}
          </div>
        )}

        {FIELDS.map((field) => (
          <div key={field.name}>
            <label htmlFor={field.name}>{field.label}</label>
            <input
              id={field.name}
              name={field.name}
              value={form[field.name] || ''}
              onChange={(event) => setForm({ ...form, [field.name]: event.target.value })}
            />
          </div>
        ))}

        <button className="btn btn-primary" type="submit" disabled={savingProfile}>
          {savingProfile ? 'Saving…' : 'Save profile'}
        </button>
      </form>

      <form className="card" onSubmit={savePassword}>
        <h2>Change password</h2>
        <label htmlFor="current">Current password</label>
        <input
          id="current"
          type="password"
          autoComplete="current-password"
          required
          value={passwords.current}
          onChange={(event) => setPasswords({ ...passwords, current: event.target.value })}
        />

        <label htmlFor="next">New password</label>
        <input
          id="next"
          type="password"
          autoComplete="new-password"
          minLength={8}
          required
          value={passwords.next}
          onChange={(event) => setPasswords({ ...passwords, next: event.target.value })}
        />
        <small className="muted">At least 8 characters, including a letter and a digit.</small>

        <button className="btn btn-primary" type="submit" disabled={savingPassword}>
          {savingPassword ? 'Updating…' : 'Update password'}
        </button>
      </form>
    </div>
  )
}
