import { useEffect, useState } from 'react'
import {
  CalendarDays,
  ChevronDown,
  CircleCheck,
  Clock3,
  Download,
  FlaskConical,
  Laptop,
  Layers,
  RefreshCw,
  TimerReset,
  TriangleAlert,
} from 'lucide-react'
import { day } from '@/lib/dates'
import { DateRangeDialog } from '@/components/DateRangeDialog'
import { Choice } from '@/components/Controls'
import { Button } from '@/components/ui/button'
import { Charts } from './Charts'
import { download, duration, load, measure, type Report, type Source } from './model'
import './analytics.css'

function Overview({ data }: { data: Report }) {
  const { summary: s } = data
  const times = data.daily.map((d) => d.latency).filter((value) => value !== null)
  const spans = [
    [
      CircleCheck,
      'Request success',
      measure(s.success_rate),
      measure(s.rated_requests, ' rated requests'),
      '#4cdeba',
    ],
    [
      Clock3,
      'Mean response',
      measure(s.latency, ' ms'),
      times.length ? measure(Math.max(...times), ' ms') + ' peak daily mean' : 'No response data',
      '#65a4ff',
    ],
    [TriangleAlert, 'Incidents', measure(s.incidents, ''), s.resolved + ' resolved in range', '#f9b467'],
    [
      TimerReset,
      'Mean resolution',
      duration(s.mttr_seconds),
      s.mttd_seconds === null ? 'No detection data' : duration(s.mttd_seconds) + ' to detect',
      '#bb9cff',
    ],
  ] as const
  return (
    <dl className="panel ar-overview">
      {spans.map(([Icon, name, value, detail, color]) => (
        <div key={name}>
          <dt>
            <Icon size={16} color={color} />
            {name}
          </dt>
          <dd>{value}</dd>
          <dd>{detail}</dd>
        </div>
      ))}
    </dl>
  )
}

function Reliability({ data }: { data: Report }) {
  const headings = [
    'Service',
    'Requests',
    'Success',
    'Error rate',
    'Mean response',
    'Incidents',
    'Mean resolution',
  ]
  return (
    <section className="panel ar-reliability">
      <h2>Service reliability</h2>
      <p>
        Success is the share of recorded responses with an HTTP status below 400. A dash indicates
        missing data.
      </p>
      <div role="table" aria-label="Service reliability">
        <div className="ar-line" role="row">
          {headings.map((label) => (
            <div role="columnheader" key={label}>
              {label}
            </div>
          ))}
        </div>
        {data.by_service.map((s) => (
          <div key={s.service} className="ar-line" role="row">
            <div role="rowheader">
              <Layers size={15} />
              {s.service}
            </div>
            {[
              measure(s.requests, ''),
              measure(s.success_rate),
              measure(s.error_rate),
              measure(s.latency, ' ms'),
              String(s.incidents),
              duration(s.mttr_seconds),
            ].map((value, i) => (
              <div role="cell" key={headings[i + 1]}>
                <span className="ar-small">{headings[i + 1]}</span>
                {value}
              </div>
            ))}
          </div>
        ))}
      </div>
    </section>
  )
}

type Query = Parameters<typeof load>[0]
const initial = (source: Source): Query => ({ source, service: 'all', metric: 'cpu' })

export default function Analytics({ local }: { local: boolean }) {
  const [query, request] = useState(() => initial('example'))
  const [snapshot, show] = useState<{ query: Query; data?: Report }>()
  const [editing, edit] = useState(false)
  const { source } = query
  useEffect(() => {
    const ctrl = new AbortController()
    load(query, AbortSignal.any([ctrl.signal, AbortSignal.timeout(20000)]))
      .then((data) => {
        if (!ctrl.signal.aborted) show({ query, data })
      })
      .catch(() => {
        if (!ctrl.signal.aborted) show({ query })
      })
    return () => ctrl.abort()
  }, [query])
  const busy = snapshot?.query !== query
  const data = snapshot?.query.source === source ? snapshot.data : undefined
  const refresh = () => request({ ...query })
  const empty = data && !data.summary.samples && !data.summary.incidents
  const covered = data?.daily.filter((d) => d.samples > 0).length ?? 0
  return (
    <div className="analytics">
      <div className="page-heading">
        <div>
          <h1>Analytics</h1>
          <p className="section-note">
            {source === 'example'
              ? 'Simulated service history'
              : 'Saved measurements from this computer'}{' '}
            · Daily reports in UTC
          </p>
        </div>
        <div className="ar-actions">
          <Button
            variant="outline"
            size="icon"
            className="control refresh"
            aria-label="Refresh report"
            disabled={busy}
            onClick={refresh}
          >
            <RefreshCw className={busy ? 'animate-spin' : ''} />
          </Button>
          <Button disabled={busy || !data || empty} onClick={() => data && download(data)}>
            <Download />
            Download CSV
          </Button>
        </div>
      </div>
      <div className="ar-row">
        <div className="ar-sources" role="group" aria-label="Report source">
          <button aria-pressed={source === 'example'} onClick={() => request(initial('example'))}>
            <FlaskConical size={15} />
            Example
          </button>
          {local && (
            <button aria-pressed={source === 'local'} onClick={() => request(initial('local'))}>
              <Laptop size={15} />
              Local host
            </button>
          )}
        </div>
        {data && (
          <div className="ar-actions" inert={busy}>
            {data.services.length > 1 && (
              <Choice
                name="Service"
                icon={Layers}
                choices={['all', ...data.services]}
                value={data.service}
                label={(value) => (value === 'all' ? 'All services' : value)}
                onChange={(service) => request({ ...query, service })}
              />
            )}
            <Button
              variant="outline"
              className="control"
              aria-label={'Date range, ' + data.start + ' to ' + data.end}
              onClick={() => edit(true)}
            >
              <CalendarDays size={15} />
              {day(data.start, data.start.slice(0, 4) !== data.end.slice(0, 4))} – {day(data.end, true)}
              <ChevronDown className="size-3.5 text-muted-foreground" />
            </Button>
          </div>
        )}
      </div>
      {editing && data && (
        <DateRangeDialog
          data={data}
          close={() => edit(false)}
          apply={(period) => {
            edit(false)
            request({ ...query, period })
          }}
        />
      )}
      {busy && (
        <p className={data ? 'sr-only' : 'panel ar-empty py-14'} role="status">
          Loading report…
        </p>
      )}
      {!busy && !data && (
        <section role="alert" className="panel ar-empty py-14">
          <h2>Report unavailable</h2>
          <p>Check that the local API is running and try again.</p>
          <Button variant="outline" onClick={refresh}>
            Retry
          </Button>
        </section>
      )}
      {data && (
        <div className="ar-body" aria-busy={busy} inert={busy}>
          {data.incidents_limited && (
            <p role="status" className="text-amber-300">
              Incident history has reached its retention limit. Earlier dates may have incomplete counts.
            </p>
          )}
          {empty ? (
            <section role="status" className="panel ar-empty py-14">
              <h2>No observations in range</h2>
              <p>Choose other dates or refresh after the next sample.</p>
              <Button variant="outline" onClick={() => request(initial(source))}>
                Reset filters
              </Button>
            </section>
          ) : (
            <>
              <Overview data={data} />
              <Charts
                data={data}
                metric={snapshot?.query.metric ?? query.metric}
                select={(metric) => request({ ...query, metric })}
              />
              <Reliability data={data} />
              <p className="ar-note">
                {measure(data.summary.samples, data.summary.samples === 1 ? ' sample' : ' samples')} ·
                Readings on {covered} of {data.daily.length} {data.daily.length === 1 ? 'day' : 'days'}.{' '}
                {data.forecast.metric === snapshot?.query.metric &&
                  data.forecast.backtest.length > 0 &&
                  'The backtest compares a linear trend with later readings. Error is measured in percentage points (pp).'}
                {data.source === 'local' &&
                  ' A partial day has fewer than 18 hours of readings or is still in progress.'}
              </p>
            </>
          )}
        </div>
      )}
    </div>
  )
}
