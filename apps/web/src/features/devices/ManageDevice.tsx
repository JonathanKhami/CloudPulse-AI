import { useState, type FormEvent } from 'react'
import { Check, Copy, Eye, EyeOff } from 'lucide-react'
import { Modal } from '@/components/Controls'
import { Button } from '@/components/ui/button'
import { device, issued, path, type Device } from './model'

function Connect({ name, token, close }: { name: string; token: string; close: () => void }) {
  const [revealed, reveal] = useState(false)
  const [copy, setCopy] = useState<'idle' | 'copied' | 'failed'>('idle')
  async function copyToken() {
    try {
      await navigator.clipboard.writeText(token)
      setCopy('copied')
    } catch {
      reveal(true)
      setCopy('failed')
    }
  }

  return (
    <Modal
      title="Connect device"
      description={
        name +
        ' is registered. Save this token in a password manager before closing. You can’t view it again.'
      }
      onClose={close}
    >
      <div className="grid min-w-0 gap-3 text-[13px] leading-relaxed">
        <p>1. On the reporting computer, open Terminal in the CloudPulse project folder and run</p>
        <code className="rounded-md border bg-background p-3 break-all text-blue-300">
          apps/api/.venv/bin/python scripts/device.py --url {window.location.origin}
        </code>
        <p className="text-muted-foreground">
          For a second computer, first forward this port through a private tunnel.
        </p>
        <p>
          2. Paste the token at the hidden prompt and press Return. Keep Terminal open to send readings.
        </p>
        <div className="rounded-md border bg-background p-3">
          <code className="block select-all break-all" aria-label="Device token">
            {revealed ? token : '••••••••••••••••••••'}
          </code>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" onClick={() => reveal(!revealed)}>
            {revealed ? <EyeOff /> : <Eye />}
            {revealed ? 'Hide token' : 'Show token'}
          </Button>
          <Button variant="outline" onClick={copyToken}>
            {copy === 'copied' ? <Check /> : <Copy />}
            {copy === 'copied' ? 'Copied' : 'Copy token'}
          </Button>
        </div>
        {copy === 'failed' && <p role="alert">Select and copy the token manually.</p>}
        <Button className="justify-self-end" onClick={close}>
          Done
        </Button>
      </div>
    </Modal>
  )
}

type Props = {
  target: 'enroll' | Device
  close: () => void
  changed: (id: string) => void
}

export default function ManageDevice({ target, close, changed }: Props) {
  const [name, setName] = useState('')
  const [token, setToken] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const enroll = target === 'enroll'
  const valid = /^[A-Za-z0-9][A-Za-z0-9 ._-]{0,47}$/.test(name.trim())

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (busy || (enroll && !valid)) return
    setBusy(true)
    setError('')
    try {
      const response = await fetch(enroll ? path : path + '/' + target.id + '/revoke', {
        method: 'POST',
        cache: 'no-store',
        signal: AbortSignal.timeout(10000),
        ...(enroll
          ? {
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ name: name.trim() }),
            }
          : {}),
      })
      if (response.status === 409)
        return setError('This name is already registered. Choose another name.')
      if (response.status === 403 || response.status === 401)
        return setError('Sign in as an administrator to manage devices.')
      if (!response.ok) throw new Error()
      const data = await response.json()
      if (enroll) {
        const result = issued.parse(data)
        setToken(result.token)
        changed(result.device.id)
      } else {
        const revoked = device.parse(data)
        if (revoked.id !== target.id || revoked.status !== 'revoked') throw new Error()
        changed(revoked.id)
        close()
      }
    } catch {
      setError(
        'Could not confirm the change. Close this dialog and refresh the device list before retrying.',
      )
    } finally {
      setBusy(false)
    }
  }

  if (token) return <Connect name={name.trim()} token={token} close={close} />
  return (
    <Modal
      title={enroll ? 'Add device' : 'Revoke access?'}
      description={
        enroll
          ? 'Register a computer to send CPU, memory and disk usage. Each computer needs its own token.'
          : target.name +
            ' will permanently lose permission to send readings. Its history stays available for the usual seven days.'
      }
      onClose={() => {
        if (!busy) close()
      }}
    >
      <form onSubmit={submit} className="grid min-w-0 gap-4">
        {enroll && (
          <label className="grid gap-2">
            Device name
            <input
              className="min-w-0 rounded-md border border-input bg-background px-3 py-2"
              value={name}
              required
              maxLength={48}
              disabled={busy}
              placeholder="Office MacBook"
              autoComplete="off"
              onChange={(e) => {
                setName(e.target.value)
                setError('')
              }}
            />
            <span className="text-xs leading-relaxed text-muted-foreground">
              Start with a letter or number. Use up to 48 English letters, digits, spaces, dots,
              underscores or hyphens. Names stay reserved after revocation.
            </span>
          </label>
        )}
        {error && (
          <p role="alert" className="text-sm text-destructive">
            {error}
          </p>
        )}
        <div className="flex flex-wrap justify-end gap-2">
          <Button type="button" variant="outline" disabled={busy} onClick={close}>
            Cancel
          </Button>
          <Button
            type="submit"
            variant={enroll ? 'default' : 'destructive'}
            disabled={busy || (enroll && !valid)}
          >
            {busy ? 'Saving…' : enroll ? 'Create token' : 'Revoke access'}
          </Button>
        </div>
      </form>
    </Modal>
  )
}
