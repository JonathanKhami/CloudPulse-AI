import { useAccess } from '@/hooks/useAccess'
import { useState } from 'react'
import {
  ArrowRight,
  ArrowUpRight,
  BellRing,
  CheckCheck,
  ChevronRight,
  CircleCheck,
  ClipboardCheck,
  Clock3,
  Hourglass,
  Pencil,
  ShieldCheck,
  Sparkles,
  SlidersHorizontal,
  Timer,
  TriangleAlert,
} from 'lucide-react'
import { Hint, Modal } from '@/components/Controls'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import { signals, measure, stamp, elapsed, type Fault, type Report, type Rule } from './model'
import type { Controller } from './useReport'

function Severity({ value }: { value: Rule['severity'] }) {
  return (
    <span
      className={cn(
        'flex items-center gap-2 text-xs capitalize',
        value === 'critical' ? 'text-rose-300' : 'text-amber-300',
      )}
    >
      <i className="dot bg-current" />
      {value}
    </span>
  )
}
function Badge({ value }: { value: Fault['status'] }) {
  return <span className={'ops-state ' + value}>{value[0].toUpperCase() + value.slice(1)}</span>
}
export function Summary({ data }: { data: Report }) {
  const resolved = data.incidents.filter((i) => i.status === 'resolved').length
  const stats = [
    {
      label: 'Active incidents',
      value: data.incidents.length - resolved,
      icon: TriangleAlert,
      color: '#fbb254',
      help: 'Open and acknowledged incidents in this source.',
    },
    {
      label: 'Resolved',
      value: resolved,
      icon: CheckCheck,
      color: '#42dcb0',
      help: 'Closed incidents in retained history.',
    },
    {
      label: 'Mean time to detect',
      value: elapsed(data.mttd_seconds),
      icon: Timer,
      color: '#619ffc',
      help: 'MTTD averages the time from the first breach to detection.',
    },
    {
      label: 'Mean time to resolve',
      value: elapsed(data.mttr_seconds),
      icon: Hourglass,
      color: '#b191ff',
      help: 'MTTR averages the time from detection to resolution for closed incidents.',
    },
  ]
  return (
    <div className="ops-stats">
      {stats.map(({ label, value, icon: Icon, color, help }) => (
        <Hint key={label} text={help}>
          <div tabIndex={0} className="panel">
            <Icon size={17} color={color} />
            <span>{label}</span>
            <strong>{value}</strong>
          </div>
        </Hint>
      ))}
    </div>
  )
}

export function History({
  data,
  inspect,
  rules,
}: {
  data: Report
  inspect: (id: string) => void
  rules: () => void
}) {
  const [status, filter] = useState('')
  const [query, search] = useState('')
  const [limit, more] = useState(10)
  const term = query.trim().toLowerCase()
  const rows = data.incidents.filter(
    (i) =>
      (!status || status === i.status) &&
      [i.id, i.service, signals[i.metric].label, i.severity].join(' ').toLowerCase().includes(term),
  )
  const local = data.source === 'local'
  return (
    <>
      <div className="ops-tools">
        <h2>Incident history</h2>
        <input
          type="search"
          aria-label="Search incidents"
          placeholder="Search incidents…"
          value={query}
          onChange={(e) => search(e.target.value)}
        />
        <select aria-label="Incident status" value={status} onChange={(e) => filter(e.target.value)}>
          <option value="">All statuses</option>
          <option value="open">Open</option>
          <option value="acknowledged">Acknowledged</option>
          <option value="resolved">Resolved</option>
        </select>
      </div>
      {!rows.length ? (
        <div className="ops-empty">
          <ShieldCheck size={27} className="text-emerald-400" />
          {data.incidents.length ? (
            <>
              <h2>No incidents match your filters</h2>
              <Button
                variant="outline"
                size="sm"
                onClick={() => {
                  filter('')
                  search('')
                }}
              >
                Clear filters
              </Button>
            </>
          ) : (
            <>
              <h2>{local ? 'No local incidents recorded' : 'No sandbox incidents recorded'}</h2>
              <p>
                {local
                  ? 'The collector checks new readings against your enabled rules every five seconds.'
                  : 'Start a simulation above and watch for the first sustained breach.'}
              </p>
              <Button size="sm" variant="outline" onClick={rules}>
                <SlidersHorizontal />
                Review rules
              </Button>
            </>
          )}
        </div>
      ) : (
        <>
          <div className="ops-row history-row ops-columns" aria-hidden>
            <span>Incident</span>
            <span>Service</span>
            <span>Severity</span>
            <span>Status</span>
            <span>Detected</span>
            <span />
          </div>
          {rows.slice(0, limit).map((item) => (
            <button key={item.id} className="ops-row history-row" onClick={() => inspect(item.id)}>
              <span className="font-medium">
                {signals[item.metric].label}
                <small>{item.id}</small>
              </span>
              <span>{item.service}</span>
              <Severity value={item.severity} />
              <Badge value={item.status} />
              <time dateTime={item.detected_at}>{stamp(item.detected_at)}</time>
              <ChevronRight size={16} />
            </button>
          ))}
          {limit < rows.length && (
            <Button className="m-3" size="sm" variant="ghost" onClick={() => more(limit + 20)}>
              Show more <ArrowRight />
            </Button>
          )}
        </>
      )}
    </>
  )
}

export function Detail({
  item,
  api,
  close,
  logs,
}: {
  item: Fault
  api: Controller
  close: () => void
  logs: () => void
}) {
  const { admin } = useAccess()
  const difference = (later: string, earlier: string) =>
    elapsed((Date.parse(later) - Date.parse(earlier)) / 1000)
  const timeline = [
    { label: 'First breach', time: item.started_at, icon: Clock3 },
    { label: 'Detected', time: item.detected_at, icon: BellRing },
    { label: 'Acknowledged', time: item.acknowledged_at, icon: ClipboardCheck },
    { label: 'Resolved', time: item.resolved_at, icon: CircleCheck },
  ]
  return (
    <Modal
      title={signals[item.metric].label}
      description={item.id + ' · ' + item.service}
      onClose={close}
    >
      <div className="flex items-center justify-between">
        <Severity value={item.severity} />
        <Badge value={item.status} />
      </div>
      <dl className="detail-list">
        <dt>Value at detection</dt>
        <dd>{measure(item.metric, item.value)}</dd>
        <dt>Threshold</dt>
        <dd>{measure(item.metric, item.threshold)}</dd>
        <dt>Time to detect</dt>
        <dd>{difference(item.detected_at, item.started_at)}</dd>
        <dt>Time to resolve</dt>
        <dd>{item.resolved_at ? difference(item.resolved_at, item.detected_at) : 'In progress'}</dd>
      </dl>
      <h2>Incident timeline</h2>
      <ol className="space-y-3">
        {timeline.map(
          ({ label, time, icon: Icon }) =>
            time && (
              <li key={label} className="flex flex-wrap items-center gap-2 text-[13px]">
                <Icon size={16} className="text-blue-400" />
                {label}
                <time dateTime={time} className="ml-auto text-muted-foreground">
                  {stamp(time)}
                </time>
              </li>
            ),
        )}
      </ol>
      {admin && item.status !== 'resolved' && (
        <p className="section-note">
          Acknowledging records that you’ve seen this incident. Recovery closes it automatically.
        </p>
      )}
      {api.error && (
        <p role="alert" className="text-rose-300">
          {api.error}
        </p>
      )}
      <div className="flex flex-wrap justify-end gap-2">
        <Button variant="outline" asChild>
          <a href={'#assistant?source=' + api.report?.source + '&incident=' + item.id}>
            <Sparkles /> Ask assistant
          </a>
        </Button>
        <Button variant="outline" onClick={logs}>
          Related logs <ArrowUpRight />
        </Button>
        {admin && item.status === 'open' && (
          <Button onClick={() => api.ack(item.id)} disabled={api.busy || api.offline}>
            <ClipboardCheck />
            Acknowledge
          </Button>
        )}
      </div>
    </Modal>
  )
}

export function Rules({ data, edit }: { data: Report; edit: (rule: Rule) => void }) {
  const { admin } = useAccess()
  return (
    <>
      <div className="ops-tools">
        <h2>Alert rules</h2>
        <p className="text-muted-foreground">
          Applies to {data.source === 'local' ? 'your local host' : 'all sandbox services'} only.
        </p>
      </div>
      {data.rules.map((rule) => {
        const { icon: Icon, color, short } = signals[rule.metric]
        return (
          <button
            key={rule.metric}
            className="ops-row rule-row"
            disabled={!admin}
            onClick={() => edit(rule)}
            aria-label={admin ? 'Edit ' + short + ' rule' : undefined}
          >
            <span className="flex items-center gap-2 font-medium">
              <Icon color={color} size={17} />
              {short}
            </span>
            <span>
              {rule.metric === 'availability'
                ? 'Service down'
                : '≥ ' + measure(rule.metric, rule.threshold)}{' '}
              · {rule.consecutive} {rule.consecutive === 1 ? 'reading' : 'readings'}
            </span>
            <Severity value={rule.severity} />
            <span className={rule.enabled ? 'text-emerald-300' : 'text-muted-foreground'}>
              {rule.enabled ? 'Enabled' : 'Off'}
            </span>
            {admin && <Pencil size={15} />}
          </button>
        )
      })}
    </>
  )
}
export function EditRule({
  api,
  initial,
  close,
}: {
  api: Controller
  initial: Rule
  close: () => void
}) {
  const [draft, set] = useState(initial)
  const single = initial.metric === 'availability'
  const info = signals[initial.metric]
  const maximum = initial.metric === 'latency' ? 5000 : 100
  const local = api.report?.source === 'local'
  return (
    <Modal
      title={'Edit ' + info.short + ' rule'}
      description={(local ? 'Local host · 5 seconds' : 'Sandbox · 2 seconds') + ' between readings'}
      onClose={close}
    >
      <form
        className="ops-form"
        onSubmit={async (e) => {
          e.preventDefault()
          if (await api.save(draft)) close()
        }}
      >
        {!single && (
          <label>
            Threshold ({info.unit})
            <input
              type="number"
              name="threshold"
              required
              min={1}
              max={maximum}
              step="any"
              value={Number.isNaN(draft.threshold) ? '' : draft.threshold}
              onChange={(e) => set({ ...draft, threshold: e.target.valueAsNumber })}
            />
          </label>
        )}
        <label>
          Consecutive readings
          <select
            value={draft.consecutive}
            onChange={(e) => set({ ...draft, consecutive: Number(e.target.value) })}
          >
            {[1, 2, 3, 4, 5].map((n) => (
              <option key={n}>{n}</option>
            ))}
          </select>
        </label>
        <label>
          Severity
          <select
            value={draft.severity}
            onChange={(e) =>
              set({ ...draft, severity: e.target.value === 'critical' ? 'critical' : 'warning' })
            }
          >
            <option value="warning">Warning</option>
            <option value="critical">Critical</option>
          </select>
        </label>
        <label className="flex items-center gap-2">
          <input
            type="checkbox"
            className="size-4 accent-blue-500"
            checked={draft.enabled}
            onChange={(e) => set({ ...draft, enabled: e.target.checked })}
          />
          Enable rule
        </label>
        <p className="section-note">
          {!draft.enabled
            ? 'Disabling this rule closes any active incident for this metric.'
            : single
              ? 'The service must report zero availability for the selected number of readings.'
              : 'An incident opens when the value reaches or exceeds the threshold for the selected number of readings.'}
        </p>
        {api.error && (
          <p className="text-rose-300" role="alert">
            {api.error}
          </p>
        )}
        <div className="flex justify-end gap-2">
          <Button type="button" variant="outline" onClick={close}>
            Cancel
          </Button>
          <Button type="submit" disabled={api.busy || api.offline}>
            Save rule
          </Button>
        </div>
      </form>
    </Modal>
  )
}
