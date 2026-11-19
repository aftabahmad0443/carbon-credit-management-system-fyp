/**
 * Single API client for the FastAPI backend.
 *
 * The browser never talks to PostgreSQL/Supabase directly and never holds
 * database credentials - every call goes through the backend API.
 */

const BASE_URL = (import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000').replace(/\/$/, '')

const TOKEN_KEY = 'carbon_session_token'

export function getStoredToken() {
  return localStorage.getItem(TOKEN_KEY)
}

export function setStoredToken(token) {
  if (token) localStorage.setItem(TOKEN_KEY, token)
  else localStorage.removeItem(TOKEN_KEY)
}

export class ApiError extends Error {
  constructor(message, code, status) {
    super(message)
    this.code = code
    this.status = status
  }
}

async function request(path, { method = 'GET', body, auth = true } = {}) {
  const headers = { 'Content-Type': 'application/json' }
  if (auth) {
    const token = getStoredToken()
    if (token) headers.Authorization = `Bearer ${token}`
  }

  const response = await fetch(`${BASE_URL}${path}`, {
    method,
    headers,
    credentials: 'include',
    body: body === undefined ? undefined : JSON.stringify(body),
  })

  let payload = null
  try {
    payload = await response.json()
  } catch {
    payload = null
  }

  if (!response.ok) {
    const error = payload?.error || {}
    throw new ApiError(
      error.message || `Request failed (${response.status})`,
      error.code || 'request_failed',
      response.status,
    )
  }
  return payload?.data ?? payload
}

export const api = {
  health: () => request('/health', { auth: false }),
  databaseHealth: () => request('/health/database', { auth: false }),

  signup: (email, password, fullName) =>
    request('/auth/signup', {
      method: 'POST',
      auth: false,
      body: { email, password, full_name: fullName },
    }),

  login: (email, password) =>
    request('/auth/login', { method: 'POST', auth: false, body: { email, password } }),

  logout: () => request('/auth/logout', { method: 'POST' }),

  me: () => request('/auth/me'),

  profile: () => request('/users/profile'),

  updateProfile: (attributes) => request('/users/profile', { method: 'PATCH', body: attributes }),

  changePassword: (currentPassword, newPassword) =>
    request('/users/change-password', {
      method: 'POST',
      body: { current_password: currentPassword, new_password: newPassword },
    }),

  // AI models: emission prediction, fraud/anomaly detection, risk scoring.
  // Backed by app/routes/emissions.py - returns a `model_not_loaded` ApiError
  // (503) until the trained .pkl files are placed in backend/app/ml_models/.
  predictEmission: (payload) => request('/emissions/predict', { method: 'POST', body: payload }),

  checkFraud: (payload) => request('/emissions/fraud-check', { method: 'POST', body: payload }),

  getRiskScore: (payload) => request('/emissions/risk-score', { method: 'POST', body: payload }),

  latestEmissions: () => request('/emissions/latest'),

  // Credits / blockchain / marketplace
  creditsSummary: () => request('/credits/summary'),
  linkWallet: (address) => request('/credits/wallet', { method: 'POST', body: { address } }),
  applyOutcome: (band, risk_score) =>
    request('/credits/apply-outcome', { method: 'POST', body: { band, risk_score } }),
  resolveGrace: (improved) => request('/credits/resolve-grace', { method: 'POST', body: { improved } }),
  completeChallenge: (id) => request(`/credits/challenges/${id}/complete`, { method: 'POST' }),
  market: () => request('/credits/market'),
  createListing: (amount, price_per_credit) =>
    request('/credits/market', { method: 'POST', body: { amount, price_per_credit } }),
  buyListing: (id) => request(`/credits/market/${id}/buy`, { method: 'POST' }),

  // Chatbot
  askChatbot: (message) => request('/chatbot/ask', { method: 'POST', body: { message } }),

  // Reports (PDF download)
  downloadReport: async (period) => {
    const token = getStoredToken()
    const response = await fetch(`${BASE_URL}/reports/${period}`, {
      credentials: 'include',
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    })
    if (!response.ok) throw new ApiError('Could not generate report', 'report_failed', response.status)
    const url = URL.createObjectURL(await response.blob())
    const a = document.createElement('a')
    a.href = url
    a.download = `carbon_${period}_report.pdf`
    a.click()
    URL.revokeObjectURL(url)
  },
}
