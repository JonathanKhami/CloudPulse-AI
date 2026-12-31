import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { LockKeyhole } from 'lucide-react'
import { AccessContext, type Role } from '@/hooks/useAccess'
import { localAllowed } from './navigation'
import { Button } from './ui/button'

type Session = { required: boolean; role: Role | null }
const offline: Session = { required: false, role: 'viewer' }
async function request(action: string, token?: string) {
  const response = await fetch('/api/v1/auth/' + action, {
    method: action === 'session' ? 'GET' : 'POST',
    headers: token ? { Authorization: 'Bearer ' + token } : {},
    cache: 'no-store',
    redirect: 'error',
    signal: AbortSignal.timeout(6000),
  })
  if (!response.ok) throw new Error()
  if (action === 'logout') return { required: true, role: null }
  const data: Session = await response.json()
  if (typeof data.required !== 'boolean' || ![null, 'admin', 'viewer'].includes(data.role))
    throw new Error()
  return data
}

export function AccessGate({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(localAllowed ? null : offline)
  const [unreachable, setUnreachable] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const generation = useRef(0)
  useEffect(() => {
    if (!localAllowed) return
    let active = true
    async function check() {
      const id = ++generation.current
      try {
        const result = await request('session')
        if (active && id === generation.current) {
          setUnreachable(false)
          setSession(result)
        }
      } catch {
        // A development dashboard must still offer its offline simulation.
        if (!active || id !== generation.current) return
        if (import.meta.env.DEV) setSession((previous) => previous ?? offline)
        else setUnreachable(true)
      }
    }
    void check()
    const timer = window.setInterval(check, 30000)
    window.addEventListener('focus', check)
    return () => {
      active = false
      window.clearInterval(timer)
      window.removeEventListener('focus', check)
    }
  }, [])
  async function change(action: 'login' | 'logout', token?: string) {
    generation.current++
    setError('')
    setBusy(true)
    try {
      const result = await request(action, token)
      generation.current++
      setSession(result)
    } catch {
      setError(
        action === 'login'
          ? 'Sign-in failed. Check your access token and connection.'
          : 'Could not sign out. Reconnect and try again.',
      )
    } finally {
      setBusy(false)
    }
  }
  function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const field = event.currentTarget.elements.namedItem('token') as HTMLInputElement
    const token = field.value.trim()
    field.value = ''
    void change('login', token)
  }
  if (unreachable)
    return (
      <div role="alert" className="mx-auto max-w-lg space-y-4 p-8">
        <h1>Connection interrupted</h1>
        <p>CloudPulse could not verify this session. Check your private connection and try again.</p>
        <Button onClick={() => window.location.reload()}>Retry connection</Button>
      </div>
    )
  if (!session)
    return (
      <p role="status" className="p-6 text-muted-foreground">
        Connecting to CloudPulse…
      </p>
    )
  if (!session.role)
    return (
      <div className="grid min-h-dvh place-items-center p-5">
        <form onSubmit={signIn} className="panel w-full max-w-sm space-y-5 p-7">
          <div className="flex items-center gap-2 font-semibold">
            <img src="/pulse.svg" width={32} alt="" />
            CloudPulse AI
          </div>
          <h1>Private dashboard</h1>
          <p className="text-sm text-muted-foreground">
            Enter your admin or viewer token. Your session lasts up to eight hours.
          </p>
          <label className="block text-sm">
            Access token
            <input
              name="token"
              required
              type="password"
              maxLength={128}
              autoComplete="off"
              className="mt-2 w-full rounded-lg border bg-background px-3 py-2"
            />
          </label>
          {error && (
            <p role="alert" className="text-rose-300">
              {error}
            </p>
          )}
          <Button disabled={busy} type="submit" className="w-full">
            <LockKeyhole />
            {busy ? 'Checking…' : 'Sign in'}
          </Button>
        </form>
      </div>
    )
  return (
    <AccessContext.Provider
      value={{
        admin: session.role === 'admin',
        protected: session.required,
        logout: () => {
          void change('logout')
        },
      }}
    >
      {error && (
        <p
          role="alert"
          className="fixed top-3 left-1/2 z-50 -translate-x-1/2 rounded bg-popover p-3 text-rose-300"
        >
          {error}
        </p>
      )}
      <div key={session.role + String(session.required)}>{children}</div>
    </AccessContext.Provider>
  )
}
