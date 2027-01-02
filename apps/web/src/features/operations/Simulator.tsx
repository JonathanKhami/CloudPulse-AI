import { useState, useEffect } from 'react'
import {
  Play,
  Square,
  Check,
  Radio,
  Activity,
  Timer,
  ShieldCheck,
  Sparkle,
  Workflow,
  ChevronRight,
  BellRing,
  Server,
  FlaskConical,
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import { demoMode } from '@/components/navigation'
import { Choice } from '@/components/Controls'
import { cn } from '@/lib/utils'
import {
  measure,
  services,
  scenarios,
  signals,
  type Scenario,
  type Service,
  type Report,
  type Rule,
} from './model'
import type { Controller } from './useReport'

function Trace({ data, metric }: { data: Report; metric: Scenario }) {
  const rule = data.rules.find((r) => r.metric === metric)
  const threshold = rule?.enabled ? rule.threshold : null
  const points = data.readings.filter((p) => p[metric] != null)
  const cap =
    metric === 'latency'
      ? Math.max(threshold ?? 0, ...points.map((p) => p[metric] ?? 0), 500) * 1.2
      : metric === 'availability'
        ? Math.max(1, ...points.map((p) => p[metric] ?? 0))
        : 100
  const y = (n: number) => 105 - Math.min(n / cap, 1) * 92
  const start = Date.parse(points[0].time)
  const domain = Math.max(2000, Date.parse(data.run?.ends_at ?? points.at(-1)!.time) - start)
  const x = (time: string) => 6 + Math.min(1, (Date.parse(time) - start) / domain) * 488
  const color = signals[metric].color
  const coords = points.map((p) => [x(p.time), y(p[metric]!)])
  const path = coords.map(([cx, cy], i) => (i ? 'L' : 'M') + cx + ' ' + cy).join(' ')
  const [cx, cy] = coords.at(-1)!
  return (
    <div className="space-y-1">
      <div className="flex items-center justify-between gap-3">
        <div className="font-medium">
          {signals[metric].short}{' '}
          <strong className="ml-1.5 text-lg font-semibold tabular-nums" style={{ color }}>
            {measure(metric, points.at(-1)![metric])}
          </strong>
        </div>
        <span className="text-xs text-muted-foreground">
          {threshold == null ? 'Rule off' : 'Threshold · ' + measure(metric, threshold)}
        </span>
      </div>
      <svg
        role="img"
        aria-label={'Simulation readings for ' + signals[metric].short}
        className="h-28 w-full"
        viewBox="0 0 500 114"
        preserveAspectRatio="none"
      >
        <defs>
          <linearGradient id="traceFill" x1="0" x2="0" y1="0" y2="1">
            <stop stopColor={color} stopOpacity=".24" />
            <stop offset="1" stopColor={color} stopOpacity=".01" />
          </linearGradient>
        </defs>
        {[13, 36, 59, 82, 105].map((row) => (
          <path key={row} d={'M0 ' + row + ' H500'} stroke="#263042" strokeDasharray="3 4" />
        ))}
        {threshold != null && (
          <path d={'M0 ' + y(threshold) + ' H500'} stroke="#ffac57" strokeDasharray="6 5" opacity=".8" />
        )}
        {points.length > 1 && (
          <>
            <path d={path + ' L' + cx + ' 112 L6 112 Z'} fill="url(#traceFill)" />
            <path
              d={path}
              fill="none"
              stroke={color}
              strokeWidth="2.1"
              vectorEffect="non-scaling-stroke"
            />
          </>
        )}
        <circle cx={cx} cy={cy} r="4" fill={color} />
      </svg>
      <div className="flex justify-between text-[11px] text-muted-foreground">
        <span>Start</span>
        <span>{points.length} samples</span>
        <span>{Math.round(domain / 1000)}s</span>
      </div>
    </div>
  )
}

function Countdown({ end }: { end: string }) {
  const [time, now] = useState(Date.now)
  useEffect(() => {
    const t = setInterval(() => now(Date.now()), 500)
    return () => clearInterval(t)
  }, [])
  const remaining = Math.max(0, Math.ceil((Date.parse(end) - time) / 1000))
  return (
    <span className="font-medium text-amber-300 tabular-nums">
      {remaining ? remaining + 's remaining' : 'Finishing…'}
    </span>
  )
}

export function Simulator({
  data,
  api,
  inspect,
  edit,
}: {
  data: Report
  api: Controller
  inspect: (id: string) => void
  edit: (rule: Rule) => void
}) {
  const { run, incidents, readings } = data
  const [mode, choose] = useState<Scenario>(
    run?.metric ?? data.last_run?.metric ?? (demoMode ? 'availability' : 'cpu'),
  )
  const [target, select] = useState<Service>(
    run?.service ?? data.last_run?.service ?? (demoMode ? 'worker-sandbox' : services[0]),
  )
  const [seconds, duration] = useState(
    run
      ? String(Math.round((Date.parse(run.ends_at) - Date.parse(run.started_at)) / 1000))
      : demoMode
        ? '15'
        : '30',
  )
  const metric = run?.metric ?? mode
  const service = run?.service ?? target
  const disabled = !!run || api.busy || api.offline
  const rule = data.rules.find((r) => r.metric === metric)!
  const active = incidents.find((item) => item.status !== 'resolved')
  const showTrace =
    (run ?? data.last_run)?.metric === metric &&
    readings.some((row) => row.service === service && row[metric] != null)
  const Marker = signals[metric].icon
  const event =
    active ??
    incidents.find(
      (i) =>
        i.service === service &&
        i.metric === metric &&
        Date.parse(i.started_at) >= Date.parse(readings[0]?.time ?? ''),
    )
  return (
    <>
      {demoMode && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-blue-400/25 bg-blue-400/5 px-5 py-4">
          <div>
            <h2>Incident walkthrough</h2>
            <p className="mt-1 text-[13px] leading-5 text-muted-foreground">
              {event?.status === 'resolved'
                ? 'Recovery recorded. Check the incident timeline and citations in the assistant.'
                : run
                  ? 'Watch the readings below. An alert opens when the configured rule is met.'
                  : 'Start a simulation, watch for an alert, then investigate the recovery. This session clears on exit.'}
            </p>
          </div>
          {event && (
            <Button asChild variant="outline">
              <a href={'#assistant?source=sandbox&incident=' + event.id}>
                <Sparkle />
                Ask assistant
              </a>
            </Button>
          )}
        </div>
      )}
      <div className="lab">
        <section className="panel lab-controls">
          <div className="flex items-center justify-between">
            <h2>Choose a failure</h2>
            <span className="flex items-center gap-1.5 text-xs text-emerald-300">
              <ShieldCheck size={15} />
              Isolated
            </span>
          </div>
          <div className="scenario-grid">
            {scenarios.map((key) => {
              const { icon: Icon, label, color } = signals[key]
              return (
                <button
                  key={key}
                  type="button"
                  aria-pressed={metric === key}
                  disabled={disabled}
                  onClick={() => choose(key)}
                >
                  <Icon size={17} color={color} />
                  {label}
                  {key === metric && <Check className="ml-auto text-blue-400" size={15} />}
                </button>
              )
            })}
          </div>
          <div className="lab-options">
            <div>
              <span>Service</span>
              {run ? (
                <b>{service}</b>
              ) : (
                <Choice<Service>
                  name="Service"
                  choices={services}
                  value={service}
                  onChange={select}
                  icon={Server}
                />
              )}
            </div>
            <div>
              <span>Duration</span>
              {run ? (
                <b>
                  {Math.round((Date.parse(run.ends_at) - Date.parse(run.started_at)) / 1000)} seconds
                </b>
              ) : (
                <Choice
                  name="Duration"
                  choices={['15', '30', '60', '120']}
                  value={seconds}
                  label={(v) => v + ' seconds'}
                  onChange={duration}
                  icon={Timer}
                />
              )}
            </div>
          </div>
          {run ? (
            <Button
              disabled={api.busy || api.offline}
              onClick={() => api.stop()}
              className="w-full border border-rose-400/35 bg-rose-500/10 text-rose-300 hover:bg-rose-500/20"
            >
              <Square size={15} fill="currentColor" />
              Stop simulation
            </Button>
          ) : (
            <Button
              disabled={disabled}
              onClick={() => api.start(metric, service, Number(seconds))}
              className="w-full"
            >
              <Play size={15} fill="currentColor" />
              Start simulation
            </Button>
          )}
        </section>
        <section className="panel lab-watch">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="flex items-center gap-2">
              <Activity size={18} className="text-blue-400" />
              Simulation monitor
            </h2>
            {api.offline ? (
              <span className="text-amber-300">Disconnected</span>
            ) : run ? (
              <Countdown end={run.ends_at} />
            ) : (
              <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
                <Radio size={15} />
                {showTrace ? 'Last run' : 'Ready'}
              </span>
            )}
          </div>
          {showTrace ? (
            <Trace data={data} metric={metric} />
          ) : (
            <div className="lab-flow">
              <div className="flex items-center justify-center">
                <span>
                  <Marker color={signals[metric].color} size={23} />
                </span>
                <i />
                <span className="lab-core">
                  <Server size={32} />
                </span>
                <i />
                <span>
                  <BellRing size={22} className="text-violet-400" />
                </span>
              </div>
              <strong>{service}</strong>
              <p>Generates sample values every two seconds.</p>
            </div>
          )}
          <div className="lab-summary">
            <div>
              <Workflow size={17} className="text-blue-400" />
              <span>
                {!rule.enabled
                  ? 'This rule is off'
                  : (metric === 'availability'
                      ? 'Down'
                      : signals[metric].short + ' ≥ ' + measure(metric, rule.threshold)) +
                    ' for ' +
                    rule.consecutive +
                    ' consecutive ' +
                    (rule.consecutive === 1 ? 'reading' : 'readings')}
              </span>
              <button onClick={() => edit(rule)} className="ml-auto text-blue-400 hover:underline">
                Edit rule
              </button>
            </div>
            <div role="status">
              {run ? (
                <Sparkle size={17} className="text-amber-300" />
              ) : (
                <FlaskConical size={17} className="text-violet-400" />
              )}
              {event ? (
                <button
                  className="flex min-w-0 flex-wrap items-center gap-2 text-left hover:text-blue-300"
                  onClick={() => inspect(event.id)}
                >
                  {event.id} · {signals[event.metric].label}
                  <span
                    className={cn(
                      'capitalize',
                      event.status === 'resolved' ? 'text-emerald-300' : 'text-amber-300',
                    )}
                  >
                    {event.status}
                  </span>
                  <ChevronRight size={15} />
                </button>
              ) : run ? (
                'Checking incoming samples…'
              ) : showTrace ? (
                'Run complete. No incident for this rule.'
              ) : (
                'Your computer and live services are unaffected.'
              )}
            </div>
          </div>
        </section>
      </div>
    </>
  )
}
