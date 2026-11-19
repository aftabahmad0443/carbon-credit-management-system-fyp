import { NavLink, useNavigate } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'

export default function Layout({ children }) {
  const { user, logout } = useAuth()
  const navigate = useNavigate()

  const handleLogout = async () => {
    await logout()
    navigate('/login', { replace: true })
  }

  return (
    <div className="app-shell">
      <header className="app-header">
        <div className="brand">
          <span className="brand-mark">CC</span>
          <div>
            <strong>Carbon Credit Management</strong>
            <small>AI-Powered Blockchain Platform</small>
          </div>
        </div>
        <nav className="app-nav">
          <NavLink to="/dashboard">Dashboard</NavLink>
          <NavLink to="/emissions">Emissions & AI</NavLink>
          <NavLink to="/credits">Credits & Blockchain</NavLink>
          <NavLink to="/reports">Reports</NavLink>
          <NavLink to="/chatbot">Assistant</NavLink>
          <NavLink to="/profile">Profile</NavLink>
        </nav>
        <div className="header-user">
          <span>{user?.full_name || user?.email}</span>
          <button type="button" className="btn btn-ghost" onClick={handleLogout}>
            Sign out
          </button>
        </div>
      </header>
      <main className="app-main">{children}</main>
    </div>
  )
}
