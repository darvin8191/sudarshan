<<<<<<< ours
import { ArrowLeft, ArrowRight, Eye, EyeOff, Fingerprint, Loader2, ShieldCheck } from 'lucide-react'
||||||| base
import {
  ArrowLeft,
  Eye,
  EyeOff,
  Github,
  Info,
  Loader2,
  LogIn,
  MessageCircle,
  ShieldCheck,
} from 'lucide-react'
=======
import {
  ArrowLeft,
  CircleAlert,
  Eye,
  EyeOff,
  Github,
  Info,
  LogIn,
  MessageCircle,
  ShieldCheck,
} from 'lucide-react'
>>>>>>> theirs
import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router'
<<<<<<< ours
import { syncSession } from '@/components/auth/AuthSync'
import { Alert, AlertDescription } from '@/components/ui/alert'
||||||| base
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
=======
import { CentredSignInFrame, PlateTitle } from '@/components/sign-in/SignInFrame'
import {
  ACTION,
  FIELD,
  FIELD_STACK,
  FORM_STACK,
  LEAD,
  PANEL_TITLE,
  RULE,
} from '@/components/sign-in/signInStyles'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
>>>>>>> theirs
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
<<<<<<< ours
import { cn } from '@/lib/utils'
||||||| base
=======
import { Spinner } from '@/components/ui/page-loader'
import { takeDeviceReturn } from '@/lib/deviceReturn'
import { readJsonReply } from '@/lib/jsonReply'
import { cn } from '@/lib/utils'
>>>>>>> theirs
import { useAuthStore } from '@/stores/authStore'
import { BrandLockup } from '@/sudarshan/BrandLockup'
import { claimTrip } from '@/sudarshan/trips' // SUDARSHAN SIO1
import { showToast } from '@/utils/toast'

// SUDARSHAN: the D login. The brand's own colours rather than the mode's
// accent, because who is signing in has not chosen Live or Analyze yet.
const FIELD =
  'h-[3.25rem] rounded-xl bg-card px-3.5 text-[1.0625rem] font-medium shadow-none md:text-[1.0625rem] focus-visible:border-[color:var(--brand)] disabled:opacity-60'
const LABEL = 'text-[0.84375rem] font-semibold text-muted-foreground'
const PRIMARY =
  'inline-flex h-14 items-center justify-center gap-2.5 rounded-[0.875rem] bg-[color:var(--brand)] px-5 text-white transition-colors outline-none hover:bg-[color:var(--brand-hover)] focus-visible:ring-[3px] focus-visible:ring-ring/50 disabled:pointer-events-none disabled:opacity-60 sd-display text-[1.4375rem] font-bold tracking-[0.04em]'

/** The faint rings behind the lockup: the icon's ring, echoed. Decoration only. */
function Rings() {
  return (
    <svg
      aria-hidden="true"
      focusable="false"
      viewBox="0 0 420 420"
      className="pointer-events-none absolute -right-40 -top-36 size-[26.25rem]"
    >
      <circle
        cx="210"
        cy="210"
        r="196"
        fill="none"
        stroke="var(--gold)"
        strokeOpacity="0.28"
        strokeWidth="1.5"
      />
      <circle
        cx="210"
        cy="210"
        r="160"
        fill="none"
        stroke="var(--brand)"
        strokeOpacity="0.11"
        strokeWidth="2"
      />
      <circle
        cx="210"
        cy="210"
        r="124"
        fill="none"
        stroke="var(--brand)"
        strokeOpacity="0.07"
        strokeWidth="1.5"
      />
    </svg>
  )
}

export default function Login() {
  const navigate = useNavigate()
  const { login: setLogin } = useAuthStore()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [totpCode, setTotpCode] = useState('')
  const [step, setStep] = useState<'password' | 'totp'>('password')
  const [showPassword, setShowPassword] = useState(false)
  const [isLoading, setIsLoading] = useState(false)
  const [isCheckingSetup, setIsCheckingSetup] = useState(true)
  const [error, setError] = useState<string | null>(null)

  // Check if setup is required or already logged in on page load
  // react-doctor-disable-next-line react-doctor/no-fetch-in-effect -- a re-run cancels the earlier check (cancelled below), so a stale reply can neither navigate nor set state
  useEffect(() => {
    // Set when this run is superseded or the page goes, so a stale check
    // neither navigates nor touches state.
    let cancelled = false
    const checkSetup = async () => {
      try {
        // First check if setup is needed
        const setupResponse = await fetch('/auth/check-setup', {
          credentials: 'include',
        })
        const setupData = await readJsonReply(setupResponse)
        if (cancelled) return
        if (setupData.needs_setup) {
          navigate('/setup', { replace: true })
          return
        }

        // Check if already logged in. SUDARSHAN SIO1 and review HIGH-2: the server clears a
        // cookie from before a logout elsewhere and answers it as signed out (every session
        // read does so since HIGH-2; ?for=login only names the caller), and this page shows
        // the form.
        const sessionResponse = await fetch('/auth/session-status?for=login', {
          credentials: 'include',
        })

        // Only process if response is successful (not 401 etc.)
        if (sessionResponse.ok) {
          const sessionData = await sessionResponse.json()
          if (cancelled) return

          if (sessionData.status === 'success' && sessionData.logged_in && sessionData.broker) {
            // Already fully logged in with broker, go to dashboard. SUDARSHAN SIO1: at most once
            // a minute, so a dashboard that sends this tab straight back (its guard still signed
            // out) leaves it on the form instead of looping (sudarshan/trips.ts).
            if (claimTrip('dashboard')) {
              navigate('/dashboard', { replace: true })
              return
            }
          } else if (
            sessionData.status === 'success' &&
            sessionData.authenticated &&
            !sessionData.logged_in
          ) {
            // Logged in but no broker, go to broker selection
            navigate('/broker', { replace: true })
            return
          }
        }
        // If session check fails (401, etc.), just stay on login page
      } catch (_err) {
      } finally {
        if (!cancelled) setIsCheckingSetup(false)
      }
    }
    checkSetup()
    return () => {
      cancelled = true
    }
  }, [navigate])

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setIsLoading(true)
    setError(null)

    try {
      // First, fetch CSRF token
      const csrfResponse = await fetch('/auth/csrf-token', {
        credentials: 'include',
      })

      if (!csrfResponse.ok) {
        setError('Failed to initialize login. Please refresh the page.')
        setIsLoading(false)
        return
      }

      const csrfData = await csrfResponse.json()

      // Create form data with CSRF token (matches original Flask template approach)
      const formData = new FormData()
      formData.append('username', username)
      formData.append('password', password)
      formData.append('csrf_token', csrfData.csrf_token)

      // Use native fetch like the original template
      const response = await fetch('/auth/login', {
        method: 'POST',
        body: formData,
        credentials: 'include',
      })

      // Check content type before parsing
      const contentType = response.headers.get('content-type')
      if (!contentType || !contentType.includes('application/json')) {
        // If redirected to setup page, inform user
        if (response.url.includes('/setup')) {
          setError('Please complete initial setup first.')
          navigate('/setup')
        } else {
          setError('Login failed. Please try again.')
        }
        setIsLoading(false)
        return
      }

      const data = await response.json()

      if (!response.ok || data.status === 'error') {
        setError(data.message || 'Login failed. Please try again.')
        if (data.redirect) {
          navigate(data.redirect)
        }
      } else if (data.status === 'totp_required') {
        // Server has accepted the password but won't issue a session
        // until TOTP verifies. Switch to the second-factor step.
        setStep('totp')
        setError(null)
      } else {
        // Set login state (broker from response if session was resumed, empty otherwise)
        setLogin(username, data.broker || '')
        // SUDARSHAN: and what the page load would have brought: the API key,
        // today's broker login, capabilities and mode. A resumed broker session
        // goes straight to the dashboard, with no reload to run AuthSync.
        await syncSession({ keepOnFailure: true })
        showToast.success('Login successful', 'system')
        // Back to the device approval page when a signed-out visit sent us
        // here; otherwise the redirect from the response, else broker login.
        navigate(takeDeviceReturn() || data.redirect || '/broker')
      }
    } catch (_err) {
      setError('Login failed. Please try again.')
    } finally {
      setIsLoading(false)
    }
  }

  const handleTotpSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setIsLoading(true)
    setError(null)

    try {
      const csrfResponse = await fetch('/auth/csrf-token', { credentials: 'include' })
      if (!csrfResponse.ok) {
        setError('Failed to verify TOTP. Please refresh the page.')
        setIsLoading(false)
        return
      }
      const { csrf_token } = await csrfResponse.json()

      const response = await fetch('/auth/login/totp', {
        method: 'POST',
        credentials: 'include',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': csrf_token,
        },
        body: JSON.stringify({ totp_code: totpCode }),
      })

      const data = await response.json()

      if (response.status === 401 && data.message?.toLowerCase().includes('expired')) {
        // Pending login window timed out — bounce back to password step.
        setError(data.message)
        setStep('password')
        setTotpCode('')
        return
      }

      if (!response.ok || data.status === 'error') {
        setError(data.message || 'Invalid TOTP code.')
        setTotpCode('')
        return
      }

      setLogin(username, data.broker || '')
      // SUDARSHAN: as after the password step (handleSubmit).
      await syncSession({ keepOnFailure: true })
      showToast.success('Login successful', 'system')
      navigate(takeDeviceReturn() || data.redirect || '/broker')
    } catch (_err) {
      setError('Failed to verify TOTP. Please try again.')
    } finally {
      setIsLoading(false)
    }
  }

  const handleBackToPassword = () => {
    setStep('password')
    setTotpCode('')
    setError(null)
  }

  // Show loading while checking setup
  if (isCheckingSetup) {
    return (
<<<<<<< ours
      <div className="flex min-h-dvh items-center justify-center bg-background">
        <Loader2 aria-hidden="true" className="size-8 animate-spin text-[color:var(--brand)]" />
        <span className="sr-only">Loading</span>
      </div>
||||||| base
      <div className="min-h-screen flex items-center justify-center">
        <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary"></div>
      </div>
=======
      <CentredSignInFrame>
        <Spinner size={32} className="text-text-2" />
      </CentredSignInFrame>
>>>>>>> theirs
    )
  }

  return (
<<<<<<< ours
    <div className="relative flex min-h-dvh flex-col overflow-hidden bg-background">
      <Rings />

      <div className="relative mx-auto flex w-full max-w-md flex-1 flex-col px-6 pt-[clamp(2.5rem,12vh,6.25rem)] pb-7 md:justify-center md:gap-10 md:pt-12">
        {/* The name in both scripts is the page's heading (owner rule 2). */}
        <h1 className="m-0">
          <BrandLockup variant="stacked" size="lg" align="start" />
        </h1>

        <div className="mt-auto rounded-[1.25rem] border bg-card p-5 shadow-[var(--shadow-raised)] md:mt-0">
          {step === 'password' ? (
            <form onSubmit={handleSubmit} className="flex flex-col gap-4">
              <div className="flex flex-col gap-1.5">
                <Label htmlFor="username" className={LABEL}>
                  Username
                </Label>
                <Input
                  id="username"
                  type="text"
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  required
                  disabled={isLoading}
                  autoComplete="username"
                  autoCapitalize="none"
                  spellCheck={false}
                  className={FIELD}
                />
              </div>

              <div className="flex flex-col gap-1.5">
                <div className="flex items-center justify-between gap-3">
                  <Label htmlFor="password" className={LABEL}>
                    Password
                  </Label>
                  <Link
                    to="/reset-password"
                    className="-my-3 inline-flex min-h-12 items-center rounded-lg px-1 text-[0.84375rem] font-semibold text-[color:var(--brand)] outline-none hover:text-[color:var(--brand-hover)] hover:underline focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    Forgot password?
                  </Link>
                </div>
                <div className="relative flex">
                  <Input
                    id="password"
                    type={showPassword ? 'text' : 'password'}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    required
                    disabled={isLoading}
                    autoComplete="current-password"
                    className={cn(FIELD, 'pr-14')}
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword(!showPassword)}
                    aria-label={showPassword ? 'Hide password' : 'Show password'}
                    aria-pressed={showPassword}
                    className="absolute top-0 right-0 flex h-[3.25rem] w-12 items-center justify-center rounded-r-xl text-muted-foreground outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    {showPassword ? (
                      <EyeOff aria-hidden="true" className="size-[1.375rem]" />
||||||| base
    <div className="min-h-screen flex items-center justify-center py-8 px-4">
      <div className="container max-w-6xl">
        <div className="flex flex-col lg:flex-row items-center justify-between gap-8 lg:gap-16">
          {/* Login Form - First on mobile */}
          <Card className="w-full max-w-md order-1 lg:order-2 shadow-xl">
            <CardHeader className="text-center">
              <div className="flex justify-center mb-4">
                <img src="/logo.png" alt="OpenAlgo" className="h-20 w-20" />
              </div>
              <CardTitle className="text-2xl">Welcome Back</CardTitle>
              <CardDescription>Sign in to your OpenAlgo account</CardDescription>
            </CardHeader>
            <CardContent>
              {step === 'password' ? (
                <form onSubmit={handleSubmit} className="space-y-4">
                  <div className="space-y-2">
                    <Label htmlFor="username">Username</Label>
                    <Input
                      id="username"
                      type="text"
                      placeholder="Enter your username"
                      value={username}
                      onChange={(e) => setUsername(e.target.value)}
                      required
                      disabled={isLoading}
                      autoComplete="username"
                    />
                  </div>

                  <div className="space-y-2">
                    <Label htmlFor="password">Password</Label>
                    <div className="relative">
                      <Input
                        id="password"
                        type={showPassword ? 'text' : 'password'}
                        placeholder="Enter your password"
                        value={password}
                        onChange={(e) => setPassword(e.target.value)}
                        required
                        disabled={isLoading}
                        autoComplete="current-password"
                        className="pr-10"
                      />
                      <Button
                        type="button"
                        variant="ghost"
                        size="icon"
                        className="absolute right-0 top-0 h-full px-3 hover:bg-transparent"
                        onClick={() => setShowPassword(!showPassword)}
                        aria-label={showPassword ? 'Hide password' : 'Show password'}
                      >
                        {showPassword ? (
                          <EyeOff className="h-4 w-4 text-muted-foreground" />
                        ) : (
                          <Eye className="h-4 w-4 text-muted-foreground" />
                        )}
                      </Button>
                    </div>
                    <div className="text-right">
                      <Link
                        to="/reset-password"
                        className="text-sm text-muted-foreground hover:text-primary"
                      >
                        Forgot password?
                      </Link>
                    </div>
                  </div>

                  {error && (
                    <Alert variant="destructive">
                      <AlertDescription>{error}</AlertDescription>
                    </Alert>
                  )}

                  <Button type="submit" className="w-full" disabled={isLoading}>
                    {isLoading ? (
                      <>
                        <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                        Signing in...
                      </>
=======
    <CentredSignInFrame>
      {/* The form comes first in the page, so it leads on a phone and takes the
          first Tab; from 1024 it sits at the right of the welcome. */}
      <div className="flex w-full max-w-6xl flex-col items-center gap-8 lg:flex-row-reverse lg:justify-between lg:gap-16">
        <section
          aria-label="Sign in"
          className={cn(
            'w-full max-w-md border border-line bg-surface px-4 py-6 md:px-8 md:py-8',
            RULE
          )}
        >
          <div className={FORM_STACK}>
            <div className="flex flex-col items-center gap-1 text-center">
              <img src="/logo.png" alt="OpenAlgo" className="mb-3 size-16" />
              <div className={cn(PANEL_TITLE, 'text-foreground')}>Welcome Back</div>
              <div className="text-sm leading-5 text-text-2">Sign in to your OpenAlgo account</div>
            </div>
            {step === 'password' ? (
              <form onSubmit={handleSubmit} className={FORM_STACK}>
                <div className={FIELD_STACK}>
                  <Label htmlFor="username">Username</Label>
                  <Input
                    id="username"
                    type="text"
                    placeholder="Enter your username"
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    required
                    disabled={isLoading}
                    autoComplete="username"
                    className={FIELD}
                  />
                </div>

                <div className={FIELD_STACK}>
                  <Label htmlFor="password">Password</Label>
                  <div className="relative">
                    <Input
                      id="password"
                      type={showPassword ? 'text' : 'password'}
                      placeholder="Enter your password"
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      required
                      disabled={isLoading}
                      autoComplete="current-password"
                      className={cn(FIELD, 'pr-11 lg:pr-9')}
                    />
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon"
                      className="absolute top-0 right-0 size-11 text-text-2 hover:bg-transparent lg:size-9"
                      onClick={() => setShowPassword(!showPassword)}
                      aria-label={showPassword ? 'Hide password' : 'Show password'}
                    >
                      {showPassword ? <EyeOff /> : <Eye />}
                    </Button>
                  </div>
                  <div className="text-right">
                    <Link
                      to="/reset-password"
                      className="inline-flex h-11 items-center rounded-sm text-sm leading-5 text-text-2 lg:h-auto hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                    >
                      Forgot password?
                    </Link>
                  </div>
                </div>

                {error && (
                  <Alert variant="destructive">
                    <CircleAlert aria-hidden="true" />
                    <AlertDescription>{error}</AlertDescription>
                  </Alert>
                )}

                <Button type="submit" className={cn(ACTION, 'w-full')} disabled={isLoading}>
                  {isLoading ? (
                    <>
                      <Spinner />
                      Signing in...
                    </>
                  ) : (
                    <>
                      <LogIn />
                      Sign in
                    </>
                  )}
                </Button>
              </form>
            ) : (
              <form onSubmit={handleTotpSubmit} className={FORM_STACK}>
                <Alert>
                  <ShieldCheck />
                  <AlertTitle>Two-factor authentication</AlertTitle>
                  <AlertDescription className="text-text-2">
                    Enter the 6-digit code from your authenticator app to complete sign-in.
                  </AlertDescription>
                </Alert>

                <div className={FIELD_STACK}>
                  <Label htmlFor="totp_code">Authentication code</Label>
                  <Input
                    id="totp_code"
                    inputMode="numeric"
                    autoComplete="one-time-code"
                    pattern="[0-9]{6}"
                    maxLength={6}
                    placeholder="123456"
                    value={totpCode}
                    onChange={(e) => setTotpCode(e.target.value.replace(/\D/g, '').slice(0, 6))}
                    disabled={isLoading}
                    autoFocus
                    required
                    className="h-11 text-center font-mono text-lg tracking-[0.3em] md:text-lg"
                  />
                </div>

                {error && (
                  <Alert variant="destructive">
                    <CircleAlert aria-hidden="true" />
                    <AlertDescription>{error}</AlertDescription>
                  </Alert>
                )}

                <div className="flex gap-2">
                  <Button
                    type="button"
                    variant="outline"
                    className={ACTION}
                    onClick={handleBackToPassword}
                    disabled={isLoading}
                  >
                    <ArrowLeft />
                    Back
                  </Button>
                  <Button
                    type="submit"
                    className={cn(ACTION, 'flex-1')}
                    disabled={isLoading || totpCode.length !== 6}
                  >
                    {isLoading ? (
                      <>
                        <Spinner />
                        Verifying...
                      </>
>>>>>>> theirs
                    ) : (
<<<<<<< ours
                      <Eye aria-hidden="true" className="size-[1.375rem]" />
||||||| base
                      <>
                        <LogIn className="mr-2 h-4 w-4" />
                        Sign in
                      </>
=======
                      'Verify code'
>>>>>>> theirs
                    )}
<<<<<<< ours
                  </button>
                </div>
              </div>

              {error && (
                <Alert variant="destructive">
                  <AlertDescription>{error}</AlertDescription>
                </Alert>
              )}

              <button type="submit" disabled={isLoading} className={cn(PRIMARY, 'mt-0.5')}>
                {isLoading ? (
                  <>
                    <Loader2 aria-hidden="true" className="size-5 animate-spin" />
                    Logging in
                  </>
                ) : (
                  <>
                    Login
                    <ArrowRight
                      aria-hidden="true"
                      className="size-5 text-[color:var(--gold)]"
                      strokeWidth={2.4}
                    />
                  </>
                )}
              </button>

              <p className="flex items-center gap-2.5 px-0.5 pt-0.5 text-[0.84375rem] leading-snug font-medium text-muted-foreground">
                <Fingerprint
                  aria-hidden="true"
                  className="size-[1.375rem] shrink-0 text-[color:var(--brand)]"
                  strokeWidth={1.7}
                />
                Saved password? Chrome fills it after your fingerprint.
              </p>
            </form>
          ) : (
            <form onSubmit={handleTotpSubmit} className="flex flex-col gap-4">
              <div className="flex items-start gap-3">
                <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-[color:var(--brand-tint)] text-[color:var(--brand)]">
                  <ShieldCheck aria-hidden="true" className="size-5" />
                </span>
                <div className="flex flex-col gap-0.5">
                  <h2 className="text-base font-bold">Two-factor authentication</h2>
                  <p className="text-sm leading-snug text-muted-foreground">
                    Enter the 6-digit code from your authenticator app to complete sign-in.
                  </p>
                </div>
              </div>

              <div className="flex flex-col gap-1.5">
                <Label htmlFor="totp_code" className={LABEL}>
                  Authentication code
                </Label>
                <Input
                  id="totp_code"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  pattern="[0-9]{6}"
                  maxLength={6}
                  value={totpCode}
                  onChange={(e) => setTotpCode(e.target.value.replace(/\D/g, '').slice(0, 6))}
                  disabled={isLoading}
                  autoFocus
                  required
                  className={cn(
                    FIELD,
                    'text-center text-[1.375rem] font-semibold tracking-[0.3em]'
                  )}
                />
              </div>

              {error && (
                <Alert variant="destructive">
                  <AlertDescription>{error}</AlertDescription>
                </Alert>
              )}

              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={handleBackToPassword}
                  disabled={isLoading}
                  className="inline-flex h-14 items-center justify-center gap-1.5 rounded-[0.875rem] border border-input bg-card px-4 text-base font-semibold text-foreground outline-none hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50 disabled:pointer-events-none disabled:opacity-60"
||||||| base
                  </Button>
                </form>
              ) : (
                <form onSubmit={handleTotpSubmit} className="space-y-4">
                  <Alert>
                    <ShieldCheck className="h-4 w-4" />
                    <AlertTitle>Two-factor authentication</AlertTitle>
                    <AlertDescription>
                      Enter the 6-digit code from your authenticator app to complete sign-in.
                    </AlertDescription>
                  </Alert>

                  <div className="space-y-2">
                    <Label htmlFor="totp_code">Authentication code</Label>
                    <Input
                      id="totp_code"
                      inputMode="numeric"
                      autoComplete="one-time-code"
                      pattern="[0-9]{6}"
                      maxLength={6}
                      placeholder="123456"
                      value={totpCode}
                      onChange={(e) => setTotpCode(e.target.value.replace(/\D/g, '').slice(0, 6))}
                      disabled={isLoading}
                      autoFocus
                      required
                      className="font-mono text-center text-lg tracking-widest"
                    />
                  </div>

                  {error && (
                    <Alert variant="destructive">
                      <AlertDescription>{error}</AlertDescription>
                    </Alert>
                  )}

                  <div className="flex gap-2">
                    <Button
                      type="button"
                      variant="outline"
                      onClick={handleBackToPassword}
                      disabled={isLoading}
                    >
                      <ArrowLeft className="mr-1 h-4 w-4" />
                      Back
                    </Button>
                    <Button
                      type="submit"
                      className="flex-1"
                      disabled={isLoading || totpCode.length !== 6}
                    >
                      {isLoading ? (
                        <>
                          <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                          Verifying...
                        </>
                      ) : (
                        'Verify code'
                      )}
                    </Button>
                  </div>
                </form>
              )}
            </CardContent>
          </Card>

          {/* Welcome Content - Second on mobile */}
          <div className="flex-1 max-w-xl text-center lg:text-left order-2 lg:order-1">
            <h1 className="text-4xl lg:text-5xl font-bold mb-6">
              Welcome to <span className="text-primary">OpenAlgo</span>
            </h1>
            <p className="text-lg lg:text-xl mb-8 text-muted-foreground">
              Sign in to your account to access your trading dashboard and manage your algorithmic
              trading strategies.
            </p>

            <Alert className="mb-6">
              <Info className="h-4 w-4" />
              <AlertTitle>First Time User?</AlertTitle>
              <AlertDescription>
                Contact your administrator to set up your account.
              </AlertDescription>
            </Alert>

            <div className="flex justify-center lg:justify-start gap-4">
              <Button variant="outline" asChild>
                <a
                  href="https://github.com/marketcalls/openalgo"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="flex items-center gap-2"
=======
                  </Button>
                </div>
              </form>
            )}
          </div>
        </section>

        <div className="flex max-w-xl flex-1 flex-col items-center gap-6 text-center lg:items-start lg:text-left">
          <div className="flex flex-col gap-3 lg:gap-4">
            <PlateTitle className="text-text-2">
              Welcome to <span className="text-foreground">OpenAlgo</span>
            </PlateTitle>
            <p className={LEAD}>
              Your complete trading ecosystem. Chart, analyze, trade and automate, all in one place.
            </p>
          </div>
          <div className="flex w-full flex-col items-center gap-6 lg:items-start">
            <Alert className="text-left">
              <Info />
              <AlertTitle>First Time User?</AlertTitle>
              <AlertDescription className="text-text-2">
                Contact your administrator to set up your account.
              </AlertDescription>
            </Alert>

            <div className="grid w-full grid-cols-2 gap-2 md:flex md:w-auto">
              <Button variant="outline" className={ACTION} asChild>
                <a
                  href="https://github.com/marketcalls/openalgo"
                  target="_blank"
                  rel="noopener noreferrer"
>>>>>>> theirs
                >
<<<<<<< ours
                  <ArrowLeft aria-hidden="true" className="size-5" />
                  Back
                </button>
                <button
                  type="submit"
                  disabled={isLoading || totpCode.length !== 6}
                  className={cn(PRIMARY, 'flex-1')}
                >
                  {isLoading ? (
                    <>
                      <Loader2 aria-hidden="true" className="size-5 animate-spin" />
                      Verifying
                    </>
                  ) : (
                    'Verify code'
                  )}
                </button>
              </div>
            </form>
          )}
||||||| base
                  <Github className="h-5 w-5" />
                  GitHub
                </a>
              </Button>
              <Button variant="outline" asChild>
                <a
                  href="https://openalgo.in/discord"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="flex items-center gap-2"
                >
                  <MessageCircle className="h-5 w-5" />
                  Discord
                </a>
              </Button>
            </div>
          </div>
=======
                  <Github />
                  GitHub
                </a>
              </Button>
              <Button variant="outline" className={ACTION} asChild>
                <a href="https://openalgo.in/discord" target="_blank" rel="noopener noreferrer">
                  <MessageCircle />
                  Discord
                </a>
              </Button>
            </div>
          </div>
>>>>>>> theirs
        </div>
      </div>
    </CentredSignInFrame>
  )
}
