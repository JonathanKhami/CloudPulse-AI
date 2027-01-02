import { useEffect, useState } from 'react'
import {
  Activity,
  ArrowUpRight,
  GitBranch,
  GitCommitHorizontal,
  RefreshCw,
  RotateCcw,
  Route,
  Server,
} from 'lucide-react'
import { z } from 'zod'
import { Button } from '@/components/ui/button'
import { Modal } from '@/components/Controls'
import { demoMode } from '@/components/navigation'
import { Rehearsal } from './Rehearsal'
import { cn } from '@/lib/utils'

const sha = z.string().regex(/^[0-9a-f]{40}$/)
const history = z.object({
  service: z.literal('cloudpulse-api'),
  revision: sha.nullable(),
  events: z.array(
    z.object({
      id: z.number(),
      time: z.iso.datetime({ offset: true }),
      service: z.literal('cloudpulse-api'),
      action: z.enum(['deploy', 'rollback']),
      revision: sha,
    }),
  ),
})
const span = z.object({
  trace_id: z.string().regex(/^[a-f0-9]{32}$/),
  span_id: z.string().regex(/^[a-f0-9]{16}$/),
  time: z.iso.datetime({ offset: true }),
  route: z.string(),
  method: z.string(),
  status: z.number(),
  duration_ms: z.number(),
})
const telemetry = z.object({ enabled: z.boolean(), traces: z.array(span) })
type Trace = z.infer<typeof span>
const format = (time: string) => new Date(time).toLocaleString()
async function read(path: string, signal: AbortSignal) {
  const response = await fetch('/api/v1/' + path, { signal, cache: 'no-store' })
  if (!response.ok) throw new Error()
  return response.json()
}
function status(code: number) {
  return (
    <span
      className={cn(
        'rounded px-2 py-1 text-xs font-semibold tabular-nums',
        code >= 500
          ? 'bg-rose-400/10 text-rose-300'
          : code >= 400
            ? 'bg-amber-400/10 text-amber-300'
            : 'bg-emerald-400/10 text-emerald-300',
      )}
    >
      {code}
    </span>
  )
}
function Timeline({ data }: { data: z.infer<typeof history> }) {
  return (
    <section className="panel">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b px-5 py-4">
        <h2 className="flex items-center gap-2">
          <GitBranch size={17} className="text-blue-400" />
          Release history
        </h2>
        <span className="text-xs text-muted-foreground">Last 100 events · Local time</span>
      </div>
      {data.events.length === 0 ? (
        <div className="flex items-start gap-4 p-6">
          <GitCommitHorizontal size={30} className="shrink-0 text-muted-foreground" />
          <div>
            <h2>No releases recorded</h2>
            <p className="mt-1 text-sm leading-6 text-muted-foreground">
              Starting the dashboard locally leaves this timeline empty. After a deployment or rollback
              passes its health check, the release script records the running Git revision here.
            </p>
          </div>
        </div>
      ) : (
        <ol className="max-h-80 divide-y overflow-auto">
          {data.events.map((event) => {
            const rollback = event.action === 'rollback'
            const Icon = rollback ? RotateCcw : GitCommitHorizontal
            return (
              <li key={event.id} className="flex flex-wrap items-center gap-x-5 gap-y-2 px-5 py-4">
                <span
                  className={cn(
                    'flex w-28 items-center gap-2 font-medium',
                    rollback ? 'text-amber-300' : 'text-emerald-300',
                  )}
                >
                  <Icon size={17} />
                  {rollback ? 'Rolled back' : 'Deployed'}
                </span>
                <span>{event.service}</span>
                <code className="min-w-0 text-xs break-all text-blue-300">{event.revision}</code>
                <time className="ml-auto text-xs text-muted-foreground" dateTime={event.time}>
                  {format(event.time)}
                </time>
              </li>
            )
          })}
        </ol>
      )}
    </section>
  )
}

function TraceViewer({ data, refresh }: { data: z.infer<typeof telemetry>; refresh: () => void }) {
  const [test, setTest] = useState<string>()
  const [detail, setDetail] = useState<Trace>()
  const [errorsOnly, filter] = useState(false)
  const [pending, start] = useState(false)
  const [failed, fail] = useState(false)
  async function run() {
    start(true)
    fail(false)
    setTest(undefined)
    try {
      const response = await fetch('/api/v1/analytics?metric=invalid', {
        signal: AbortSignal.timeout(6000),
      })
      const id = response.headers.get('X-Trace-Id')
      await response.text()
      if (response.status !== 422 || !id) throw new Error()
      setTest(id)
      filter(true)
      refresh()
    } catch {
      fail(true)
    } finally {
      start(false)
    }
  }
  const sample = data.traces.find((row) => row.trace_id === test)
  const rows = data.traces.filter((row) => !errorsOnly || row.status >= 400)
  return (
    <section className="panel min-w-0">
      <div className="flex flex-wrap items-center justify-between gap-4 border-b p-5">
        <div>
          <h2 className="flex items-center gap-2">
            <Activity size={18} className="text-blue-400" />
            Request traces
          </h2>
          <p className="mt-2 text-xs leading-5 text-muted-foreground">
            {data.enabled
              ? 'Inspect up to 100 real requests to this API. The trace check sends one invalid analytics filter to trigger a safe 422 response.'
              : 'Restart the launcher with --observe to capture requests in memory and log their trace IDs in Terminal.'}
          </p>
        </div>
        {data.enabled && (
          <Button onClick={run} disabled={pending}>
            <Route />
            {pending ? 'Checking…' : 'Run trace check'}
          </Button>
        )}
      </div>
      {data.enabled && (
        <>
          {failed && (
            <p role="alert" className="m-5 text-rose-300">
              Trace check failed. Refresh the list and check the API connection.
            </p>
          )}
          {test && (
            <div
              role="status"
              className="mx-5 mt-4 space-y-1 rounded-lg border border-blue-400/20 bg-blue-400/5 p-3 text-sm"
            >
              <p>
                {sample?.status === 422
                  ? 'Trace matched · The API rejected the invalid filter as expected.'
                  : 'The API returned 422. Refresh to look for its trace in recent requests.'}
              </p>
              <code className="block text-xs break-all text-blue-300">{test}</code>
            </div>
          )}
          <div className="flex items-center justify-between gap-3 px-5 py-4 text-xs text-muted-foreground">
            <span>
              {rows.length} {rows.length === 1 ? 'request' : 'requests'} · Newest first
            </span>
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={errorsOnly} onChange={(e) => filter(e.target.checked)} />
              Errors only
            </label>
          </div>
          <div className="max-h-96 divide-y overflow-auto border-t">
            {rows.length === 0 && (
              <p className="p-5 text-muted-foreground">No matching requests in this snapshot.</p>
            )}
            {rows.map((row) => (
              <button
                key={row.trace_id}
                className="flex w-full flex-wrap items-center gap-3 px-5 py-3 text-left text-sm hover:bg-secondary focus-visible:-outline-offset-2"
                onClick={() => setDetail(row)}
              >
                {status(row.status)}
                <code className="min-w-0 flex-1 text-xs break-all">
                  {row.method} {row.route}
                </code>
                <span className="text-xs tabular-nums">{row.duration_ms.toFixed(2)} ms</span>
                <time
                  className="hidden w-44 text-right text-xs text-muted-foreground sm:block"
                  dateTime={row.time}
                >
                  {format(row.time)}
                </time>
                <ArrowUpRight className="text-muted-foreground" size={15} />
              </button>
            ))}
          </div>
          {detail && (
            <Modal
              title="Trace details"
              description="Match the trace ID with the JSON request log in Terminal."
              onClose={() => setDetail(undefined)}
            >
              <div className="flex items-center gap-3">
                {status(detail.status)}
                <code className="break-all">
                  {detail.method} {detail.route}
                </code>
              </div>
              <dl className="space-y-3">
                {[
                  ['Trace ID', detail.trace_id],
                  ['Span ID', detail.span_id],
                  ['Started (UTC)', detail.time],
                  ['Duration', detail.duration_ms + ' ms'],
                ].map(([label, value]) => (
                  <div key={label}>
                    <dt className="text-xs text-muted-foreground">{label}</dt>
                    <dd className="mt-1 font-mono text-sm break-all">{value}</dd>
                  </div>
                ))}
              </dl>
            </Modal>
          )}
        </>
      )}
    </section>
  )
}

export default function Deployments({ admin }: { admin: boolean }) {
  const [snapshot, set] = useState<{
    release: z.infer<typeof history>
    activity: z.infer<typeof telemetry> | null
  }>()
  const [failure, fail] = useState(false)
  const [count, update] = useState(0)
  function refresh() {
    update((n) => n + 1)
  }
  useEffect(() => {
    const stop = new AbortController()
    const signal = AbortSignal.any([stop.signal, AbortSignal.timeout(8000)])
    async function load() {
      try {
        const [release, activity] = await Promise.all([
          read('releases', signal).then((v) => history.parse(v)),
          admin ? read('observability/traces', signal).then((v) => telemetry.parse(v)) : null,
        ])
        if (!stop.signal.aborted) {
          set({ release, activity })
          fail(false)
        }
      } catch {
        if (!stop.signal.aborted) fail(true)
      }
    }
    void load()
    return () => stop.abort()
  }, [count, admin])
  return (
    <>
      <div className="page-heading">
        <h1>Deployments</h1>
        <Button onClick={refresh} variant="outline">
          <RefreshCw />
          Refresh
        </Button>
      </div>
      {failure && (
        <p role="alert" className="text-amber-300">
          Could not refresh the deployment data. {snapshot ? 'Showing the last snapshot. ' : ''}Check
          your connection and try again.
        </p>
      )}
      {!snapshot && !failure && <p role="status">Reading release history…</p>}
      {snapshot && (
        <>
          <section className="panel grid min-w-0 divide-y sm:grid-cols-3 sm:divide-x sm:divide-y-0">
            {(
              [
                [Server, 'Service', snapshot.release.service],
                [
                  GitCommitHorizontal,
                  'Running revision',
                  snapshot.release.revision?.slice(0, 12) ??
                    (demoMode ? 'Temporary demo' : 'Development build'),
                ],
                [
                  Activity,
                  'Request tracing',
                  snapshot.activity ? (snapshot.activity.enabled ? 'Enabled' : 'Off') : 'Admin only',
                ],
              ] as const
            ).map(([Icon, label, value]) => (
              <div key={label} className="p-5">
                <div className="mb-2 flex items-center gap-2 text-xs text-muted-foreground">
                  <Icon size={16} />
                  {label}
                </div>
                <strong className="text-lg font-semibold">{value}</strong>
              </div>
            ))}
          </section>
          {demoMode ? <Rehearsal /> : <Timeline data={snapshot.release} />}
          {snapshot.activity && <TraceViewer data={snapshot.activity} refresh={refresh} />}
        </>
      )}
    </>
  )
}
