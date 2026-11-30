/**
 * Top navigation bar — application shell header.
 * Displays brand logo, environment badge, navigation links, and user authentication status.
 */

import { Link, useLocation, useNavigate } from 'react-router-dom'
import { Brain, Calendar, LayoutDashboard, LogOut, Plug } from 'lucide-react'
import { Button } from '@/components/ui/Button'
import { config } from '@/config'
import { authService } from '@/services/auth'
import { useAuthStore } from '@/stores/authStore'

export function Navbar() {
  const navigate = useNavigate()
  const location = useLocation()
  const { user, isAuthenticated, refreshToken, logout } = useAuthStore()

  const handleLogout = async () => {
    try {
      if (refreshToken) {
        await authService.logout(refreshToken)
      }
    } catch {
      // Proceed with local logout regardless of network status
    } finally {
      logout()
      navigate('/login')
    }
  }

  return (
    <header className="sticky top-0 z-50 border-b border-surface-200 bg-white/80 backdrop-blur-sm">
      <div className="mx-auto flex h-14 max-w-screen-xl items-center justify-between px-6">
        {/* Brand */}
        <Link to="/" className="flex items-center gap-2.5 transition-opacity hover:opacity-90">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-brand-600 shadow-sm">
            <Brain className="h-4 w-4 text-white" aria-hidden="true" />
          </div>
          <span className="text-sm font-semibold tracking-tight text-surface-900">
            {config.appName}
          </span>
        </Link>

        {/* Center / Left navigation links for authenticated users */}
        {isAuthenticated && (
          <nav className="hidden md:flex items-center gap-1">
            <Link
              to="/"
              className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition-colors ${
                location.pathname === '/'
                  ? 'bg-brand-50 text-brand-700 font-semibold'
                  : 'text-surface-600 hover:text-surface-900 hover:bg-surface-100'
              }`}
            >
              <LayoutDashboard className="h-3.5 w-3.5" />
              Dashboard
            </Link>
            <Link
              to="/meetings"
              className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition-colors ${
                location.pathname.startsWith('/meetings')
                  ? 'bg-brand-50 text-brand-700 font-semibold'
                  : 'text-surface-600 hover:text-surface-900 hover:bg-surface-100'
              }`}
            >
              <Calendar className="h-3.5 w-3.5" />
              Meetings
            </Link>
            <Link
              to="/integrations"
              className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition-colors ${
                location.pathname === '/integrations'
                  ? 'bg-brand-50 text-brand-700 font-semibold'
                  : 'text-surface-600 hover:text-surface-900 hover:bg-surface-100'
              }`}
            >
              <Plug className="h-3.5 w-3.5" />
              Integrations
            </Link>
          </nav>
        )}

        {/* Right side navigation & user section */}
        <div className="flex items-center gap-3">
          <Link
            to="/status"
            className="rounded-full bg-surface-100 px-2.5 py-1 text-xs font-medium text-surface-600 hover:bg-surface-200 transition-colors"
          >
            System Status
          </Link>

          {isAuthenticated && user ? (
            <div className="flex items-center gap-3 pl-2 border-l border-surface-200">
              <div className="flex items-center gap-2">
                <div className="flex h-7 w-7 items-center justify-center rounded-full bg-brand-100 text-brand-700 font-semibold text-xs">
                  {user.full_name?.charAt(0) || user.email.charAt(0).toUpperCase()}
                </div>
                <div className="hidden sm:block text-left">
                  <p className="text-xs font-medium text-surface-900 leading-none">
                    {user.full_name || user.email}
                  </p>
                  <p className="text-[10px] text-surface-400 leading-tight">
                    {user.email}
                  </p>
                </div>
              </div>
              <Button
                variant="ghost"
                size="sm"
                onClick={handleLogout}
                aria-label="Sign out"
                leftIcon={<LogOut className="h-3.5 w-3.5" />}
              >
                Sign Out
              </Button>
            </div>
          ) : (
            <div className="flex items-center gap-2 pl-2 border-l border-surface-200">
              <Link to="/login">
                <Button variant="ghost" size="sm">
                  Sign In
                </Button>
              </Link>
              <Link to="/register">
                <Button variant="primary" size="sm">
                  Get Started
                </Button>
              </Link>
            </div>
          )}
        </div>
      </div>
    </header>
  )
}
