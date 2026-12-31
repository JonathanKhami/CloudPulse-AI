import { useState } from 'react'
import { Laptop, Plus, RefreshCw, ShieldOff } from 'lucide-react'
import { Button } from '@/components/ui/button'
import History from './History'
import ManageDevice from './ManageDevice'
import { path, registry, usePolling, type Device, type Period } from './model'

const colors = {
  online: 'text-emerald-300 bg-emerald-400/10',
  pending: 'text-amber-300 bg-amber-400/10',
  offline: 'text-rose-300 bg-rose-400/10',
  revoked: 'text-slate-300 bg-slate-400/10',
}

function Status({ status }: Pick<Device, 'status'>) {
  return (
    <span
      className={
        'inline-flex items-center gap-1.5 rounded-full px-2 py-1 text-[11px] font-medium capitalize ' +
        colors[status]
      }
    >
      <i className="size-1.5 rounded-full bg-current" />
      {status}
    </span>
  )
}

function LastSeen({ last_seen }: Pick<Device, 'last_seen'>) {
  return (
    <span className="text-xs leading-relaxed text-muted-foreground">
      Last seen{' '}
      {last_seen ? <time dateTime={last_seen}>{new Date(last_seen).toLocaleString()}</time> : '—'}
    </span>
  )
}

export default function Devices({ admin }: { admin: boolean }) {
  const [revision, setRevision] = useState(0)
  const [selected, select] = useState<string>()
  const [period, setPeriod] = useState<Period>('1h')
  const [target, manage] = useState<'enroll' | Device>()
  const result = usePolling(path, registry, revision)
  const devices = result?.data?.devices
  const active =
    devices?.find((row) => row.id === selected) ??
    devices?.find((row) => row.status !== 'revoked') ??
    devices?.[0]
  const refresh = () => setRevision((value) => value + 1)
  const add = (
    <Button onClick={() => manage('enroll')}>
      <Plus />
      Add device
    </Button>
  )
  return (
    <>
      <div className="page-heading">
        <div>
          <h1>Devices</h1>
          <p className="section-note">Connected computers · Refreshes every 10 seconds</p>
        </div>
        <div className="flex items-center gap-2">
          <Button
            variant="outline"
            className="control refresh"
            size="icon"
            aria-label="Refresh devices"
            onClick={refresh}
          >
            <RefreshCw />
          </Button>
          {admin && active && add}
        </div>
      </div>
      {!result ? (
        <div className="panel py-16 text-center" role="status">
          Loading devices…
        </div>
      ) : !devices ? (
        <section className="panel grid justify-items-center gap-3 p-10 text-center" role="alert">
          <h2>Device list unavailable</h2>
          <p className="section-note">Check the API connection and your sign-in.</p>
          <Button variant="outline" onClick={refresh}>
            Retry
          </Button>
        </section>
      ) : !active ? (
        <section className="panel flex flex-col items-center gap-3 px-5 py-16 text-center">
          <div className="mb-1 rounded-2xl border border-blue-400/20 bg-blue-400/10 p-4 text-blue-400">
            <Laptop size={32} />
          </div>
          <h2 className="text-lg">No devices registered</h2>
          <p className="section-note mb-2 max-w-sm">
            Track CPU, memory and disk usage across your computers.{' '}
            {admin
              ? 'Add your first device to get a token and setup instructions.'
              : 'Ask an administrator to register the first device.'}
          </p>
          {admin && add}
        </section>
      ) : (
        <div className="grid items-start gap-[var(--gap)] lg:grid-cols-[minmax(265px,29%)_minmax(0,1fr)]">
          <section className="panel min-w-0 overflow-hidden" aria-label="Registered devices">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b p-4">
              <h2>Computers</h2>
              <span className="text-xs text-muted-foreground">
                {devices.filter((row) => row.status === 'online').length} of {devices.length} online
              </span>
            </div>
            <div className="max-h-52 overflow-y-auto lg:max-h-[65vh]">
              {devices.map((row) => (
                <button
                  key={row.id}
                  aria-pressed={row.id === active.id}
                  onClick={() => select(row.id)}
                  className="grid w-full gap-1 border-b border-l-2 border-l-transparent p-4 text-left last:border-b-0 hover:bg-accent/60 focus-visible:-outline-offset-2 aria-pressed:border-l-blue-400 aria-pressed:bg-blue-500/10"
                >
                  <span className="flex items-center justify-between gap-2">
                    <span className="truncate font-medium" title={row.name}>
                      {row.name}
                    </span>
                    <Status status={row.status} />
                  </span>
                  <LastSeen last_seen={row.last_seen} />
                </button>
              ))}
            </div>
          </section>
          <section
            className="panel grid min-w-0 grid-cols-1 gap-5 p-4 sm:p-5"
            aria-label="Device details"
          >
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="min-w-0">
                <div className="mb-1 flex flex-wrap items-center gap-2">
                  <Laptop size={18} className="text-blue-400" />
                  <h2 className="text-base [overflow-wrap:anywhere]">{active.name}</h2>
                  <Status status={active.status} />
                </div>
                <LastSeen last_seen={active.last_seen} />
              </div>
              {admin && active.status !== 'revoked' && (
                <Button variant="outline" size="sm" onClick={() => manage(active)}>
                  <ShieldOff />
                  Revoke access
                </Button>
              )}
            </div>
            <History
              device={active}
              period={period}
              setPeriod={setPeriod}
              revision={revision}
              refresh={refresh}
            />
            <p className="border-t pt-3 text-xs leading-relaxed text-muted-foreground">
              {active.status === 'revoked'
                ? 'Access revoked. This token can no longer send readings.'
                : 'Devices go offline after 30 seconds without a reading.'}{' '}
              History covers the last seven days.
            </p>
          </section>
        </div>
      )}
      {admin && target && (
        <ManageDevice
          target={target}
          close={() => manage(undefined)}
          changed={(id) => {
            select(id)
            refresh()
          }}
        />
      )}
    </>
  )
}
