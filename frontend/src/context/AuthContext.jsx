import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { api, getStoredToken, setStoredToken } from '../services/api'

const AuthContext = createContext(null)

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  const loadSession = useCallback(async () => {
    if (!getStoredToken()) {
      setUser(null)
      setLoading(false)
      return
    }
    try {
      const data = await api.me()
      setUser(data.user)
      setError(null)
    } catch {
      setStoredToken(null)
      setUser(null)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadSession()
  }, [loadSession])

  const login = useCallback(async (email, password) => {
    setError(null)
    const data = await api.login(email, password)
    setStoredToken(data.access_token)
    setUser(data.user)
    return data
  }, [])

  const signup = useCallback(async (email, password, fullName) => {
    setError(null)
    const data = await api.signup(email, password, fullName)
    if (data.access_token) {
      setStoredToken(data.access_token)
      setUser(data.user)
    }
    return data
  }, [])

  const logout = useCallback(async () => {
    try {
      await api.logout()
    } catch {
      // Local sign-out still proceeds if the backend call fails.
    }
    setStoredToken(null)
    setUser(null)
  }, [])

  const refreshProfile = useCallback(async () => {
    const data = await api.profile()
    setUser(data.profile)
    return data.profile
  }, [])

  const value = useMemo(
    () => ({ user, loading, error, setError, login, signup, logout, refreshProfile }),
    [user, loading, error, login, signup, logout, refreshProfile],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const context = useContext(AuthContext)
  if (!context) throw new Error('useAuth must be used inside AuthProvider')
  return context
}
