import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { control, primary } from '../components/Ledger'
import { useAuth } from '../context/AuthContext'
import { isFirebaseConfigured, mapFirebaseError, missingFirebaseKeys } from '../services/firebase'

function AuthShell({ title, subtitle, children }) {
  return (
    <div className="flex min-h-screen items-center justify-center bg-canvas px-4 py-10">
      <div className="w-full max-w-[400px] border border-line-strong bg-surface p-6">
        <div className="mb-6 border-b border-line pb-4">
          <div className="text-xl font-semibold tracking-[-0.055em]">StockWise</div>
          <div className="numbers text-[10px] text-ink-muted">inventory / ops</div>
        </div>
        <h1 className="text-lg font-semibold tracking-tight">{title}</h1>
        {subtitle && <p className="mt-1 mb-5 text-xs text-ink-secondary">{subtitle}</p>}
        {!isFirebaseConfigured && (
          <div role="alert" className="mb-4 border border-[#b91c1c] bg-canvas p-3 text-xs text-[#991b1b]">
            <div className="font-semibold">Firebase configuration incomplete</div>
            <p className="mt-1">Missing environment keys: <span className="numbers">{missingFirebaseKeys.join(', ')}</span></p>
          </div>
        )}
        {children}
      </div>
    </div>
  )
}

export function LoginPage() {
  const { login } = useAuth()
  const navigate = useNavigate()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function handleSubmit(e) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      const user = await login(email, password)
      navigate(user.emailVerified ? '/' : '/verify-email', { replace: true })
    } catch (err) {
      setError(mapFirebaseError(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthShell title="Sign in" subtitle="Access your inventory workspace and uploaded datasets.">
      <form className="space-y-4" onSubmit={handleSubmit}>
        <label className="block space-y-1 text-xs">
          <span>Email</span>
          <input
            type="email"
            required
            autoComplete="email"
            className={`${control} block w-full`}
            value={email}
            onChange={e => setEmail(e.target.value)}
          />
        </label>
        <label className="block space-y-1 text-xs">
          <span>Password</span>
          <input
            type="password"
            required
            autoComplete="current-password"
            className={`${control} block w-full`}
            value={password}
            onChange={e => setPassword(e.target.value)}
          />
        </label>
        {error && <p role="alert" className="border-l-2 border-[#b91c1c] pl-3 text-xs text-[#991b1b]">{error}</p>}
        <button type="submit" disabled={busy || !isFirebaseConfigured} className={`${primary} w-full`}>
          {busy ? 'Signing in...' : 'Sign in'}
        </button>
      </form>
      <div className="mt-5 flex items-center justify-between border-t border-line pt-4 text-xs text-ink-secondary">
        <Link to="/register" className="text-accent hover:underline">Create account</Link>
        <Link to="/forgot-password" className="hover:underline">Forgot password</Link>
      </div>
    </AuthShell>
  )
}

export function RegisterPage() {
  const { register } = useAuth()
  const navigate = useNavigate()
  const [displayName, setDisplayName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function handleSubmit(e) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      await register(email, password, displayName)
      navigate('/verify-email', { replace: true })
    } catch (err) {
      setError(mapFirebaseError(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthShell title="Create account" subtitle="We will send an activation link to verify your email.">
      <form className="space-y-4" onSubmit={handleSubmit}>
        <label className="block space-y-1 text-xs">
          <span>Name</span>
          <input
            type="text"
            autoComplete="name"
            className={`${control} block w-full`}
            value={displayName}
            onChange={e => setDisplayName(e.target.value)}
          />
        </label>
        <label className="block space-y-1 text-xs">
          <span>Email</span>
          <input
            type="email"
            required
            autoComplete="email"
            className={`${control} block w-full`}
            value={email}
            onChange={e => setEmail(e.target.value)}
          />
        </label>
        <label className="block space-y-1 text-xs">
          <span>Password</span>
          <input
            type="password"
            required
            minLength={6}
            autoComplete="new-password"
            className={`${control} block w-full`}
            value={password}
            onChange={e => setPassword(e.target.value)}
          />
        </label>
        {error && <p role="alert" className="border-l-2 border-[#b91c1c] pl-3 text-xs text-[#991b1b]">{error}</p>}
        <button type="submit" disabled={busy || !isFirebaseConfigured} className={`${primary} w-full`}>
          {busy ? 'Creating account...' : 'Create account'}
        </button>
      </form>
      <div className="mt-5 border-t border-line pt-4 text-xs text-ink-secondary">
        Already registered? <Link to="/login" className="text-accent hover:underline">Sign in</Link>
      </div>
    </AuthShell>
  )
}

export function ForgotPasswordPage() {
  const { sendPasswordReset } = useAuth()
  const [email, setEmail] = useState('')
  const [busy, setBusy] = useState(false)
  const [sent, setSent] = useState(false)
  const [error, setError] = useState('')

  async function handleSubmit(e) {
    e.preventDefault()
    setBusy(true)
    setError('')
    setSent(false)
    try {
      await sendPasswordReset(email)
      setSent(true)
    } catch (err) {
      setError(mapFirebaseError(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthShell title="Reset password" subtitle="Enter your account email to receive a reset link.">
      <form className="space-y-4" onSubmit={handleSubmit}>
        <label className="block space-y-1 text-xs">
          <span>Email</span>
          <input
            type="email"
            required
            autoComplete="email"
            className={`${control} block w-full`}
            value={email}
            onChange={e => setEmail(e.target.value)}
          />
        </label>
        {error && <p role="alert" className="border-l-2 border-[#b91c1c] pl-3 text-xs text-[#991b1b]">{error}</p>}
        {sent && (
          <p className="border-l-2 border-accent pl-3 text-xs text-ink">
            Reset email sent if an account exists for <span className="numbers">{email}</span>.
          </p>
        )}
        <button type="submit" disabled={busy || !isFirebaseConfigured} className={`${primary} w-full`}>
          {busy ? 'Sending...' : 'Send reset link'}
        </button>
      </form>
      <div className="mt-5 border-t border-line pt-4 text-xs text-ink-secondary">
        <Link to="/login" className="text-accent hover:underline">Back to sign in</Link>
      </div>
    </AuthShell>
  )
}

export function VerifyEmailPage() {
  const { user, resendCooldown, resendVerification, refreshVerificationStatus, logout } = useAuth()
  const navigate = useNavigate()
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  async function handleCheck() {
    setBusy(true)
    setError('')
    setMessage('')
    try {
      const verified = await refreshVerificationStatus()
      if (verified) {
        navigate('/', { replace: true })
      } else {
        setMessage('Email is still unverified. Click the link in your inbox, then check again.')
      }
    } catch (err) {
      setError(mapFirebaseError(err))
    } finally {
      setBusy(false)
    }
  }

  async function handleResend() {
    setError('')
    setMessage('')
    try {
      await resendVerification()
      setMessage('Activation link sent. Check your inbox and spam folder.')
    } catch (err) {
      setError(mapFirebaseError(err))
    }
  }

  return (
    <AuthShell
      title="Verify your email"
      subtitle="Account activation is required before accessing datasets or forecasts."
    >
      <div className="space-y-4 text-xs">
        <div className="border border-line bg-canvas p-3">
          <div className="text-ink-muted">Signed in as</div>
          <div className="numbers mt-0.5 font-medium text-ink">{user?.email || '—'}</div>
          <p className="mt-2 text-ink-secondary">
            Open the activation link sent to this address. If you do not see it within a minute, check your spam or junk folder.
          </p>
        </div>
        {message && <p className="border-l-2 border-accent pl-3 text-ink">{message}</p>}
        {error && <p role="alert" className="border-l-2 border-[#b91c1c] pl-3 text-[#991b1b]">{error}</p>}
        <button type="button" disabled={busy} onClick={handleCheck} className={`${primary} w-full`}>
          {busy ? 'Checking...' : "I've verified my email"}
        </button>
        <button
          type="button"
          disabled={resendCooldown > 0}
          onClick={handleResend}
          className={`${control} w-full`}
        >
          {resendCooldown > 0 ? `Resend activation link (${resendCooldown}s)` : 'Resend activation link'}
        </button>
      </div>
      <div className="mt-5 border-t border-line pt-4 text-xs">
        <button type="button" onClick={() => logout()} className="text-ink-secondary hover:underline">
          Sign out
        </button>
      </div>
    </AuthShell>
  )
}
