import { useId, useState, useMemo } from 'react'
import {
  ArrowDownRight,
  ArrowUpRight,
  ArrowLeftRight,
  Cpu,
  MemoryStick,
  Maximize2,
  Timer,
  HardDrive,
  CircleAlert,
} from 'lucide-react'
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Hint, Modal } from '@/components/Controls'
import { Button } from '@/components/ui/button'
import { TimeRange } from './TimeRange'
import { withGaps } from './timeline'
import { type WindowKey } from '@/data/fleet'

const series = {
  disk: { label: 'Disk usage', color: '#2dd4a0', icon: HardDrive, unit: '%' },
  error_rate: { label: 'API error rate', color: '#fb7185', icon: CircleAlert, unit: '%' },
  cpu: { label: 'CPU utilization', color: '#478fff', icon: Cpu, unit: '%' },
  memory: { label: 'Memory usage', color: '#a27aff', icon: MemoryStick, unit: '%' },
  inbound: { label: 'Inbound', color: '#22d3de', icon: ArrowLeftRight, unit: 'Mbps' },
  outbound: { label: 'Outbound', color: '#458bff', icon: ArrowLeftRight, unit: 'Mbps' },
  latency: { label: 'API response time', color: '#f7ae49', icon: Timer, unit: 'ms' },
}
const primary = ['cpu', 'memory', 'inbound', 'latency'] as const
type Metric = keyof typeof series
type ChartId = Exclude<Metric, 'outbound'>
type Point = { time: number } & Partial<Record<Metric, number | null>>
type Mode = 'demo' | 'local' | 'all'
const info: Record<ChartId, string> = {
  cpu: 'Whole-system CPU utilization measured between consecutive samples.',
  memory: 'Physical memory usage reported by the operating system.',
  inbound: 'Received and sent traffic summed across non-loopback interfaces, in Mbps.',
  latency:
    'Mean server time for CloudPulse HTTP requests completed in each sample. Gaps indicate no requests or missing data.',
  disk: 'Utilization of the root filesystem as reported by the operating system.',
  error_rate:
    'Percentage of CloudPulse HTTP requests with a 4xx or 5xx response. Idle intervals have no rate.',
}

function formatValue(value: number | null | undefined, metric: Metric) {
  if (value == null) return '—'
  if (metric === 'latency') return value.toLocaleString('en-US', { maximumFractionDigits: 3 })
  if (value > 0 && value < 0.001) return '<0.001'
  return value.toFixed(value > 0 && value < 1 ? 3 : 1)
}
const seconds = new Intl.DateTimeFormat('en-GB', {
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
})
interface ChartProps {
  data: Point[]
  mode?: Mode
  range: WindowKey
  onRange: (value: WindowKey) => void
}
const stampDate = new Intl.DateTimeFormat('en-GB', {
  day: 'numeric',
  month: 'short',
  hour: '2-digit',
  minute: '2-digit',
})
const day = new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric' })
const clock = new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit' })
const stamp = new Intl.DateTimeFormat('en-GB', {
  day: 'numeric',
  month: 'short',
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
})

function axisTicks(metric: ChartId, data: Point[]) {
  if (series[metric].unit === '%') return [0, 25, 50, 75, 100]
  const peak = Math.max(
    ...data.map((p) => Math.max(p[metric] ?? 0, metric === 'inbound' ? (p.outbound ?? 0) : 0)),
  )
  const factor = 10 ** Math.floor(Math.log10(Math.max(peak, 0.004) / 4))
  const step =
    ([1, 1.5, 2, 2.5, 3, 4, 5, 6, 7.5, 8, 10].find((n) => n * factor * 4 >= peak) ?? 10) * factor
  return [0, step, step * 2, step * 3, step * 4]
}

function Plot({
  metric,
  data,
  range,
  large,
}: {
  metric: ChartId
  data: Point[]
  range: WindowKey
  large: boolean
}) {
  const id = useId()
  const traces: Metric[] = metric === 'inbound' ? ['inbound', 'outbound'] : [metric]
  const ticks = axisTicks(metric, data)
  const start = data[0].time
  const end = Math.max(start + 1000, data[data.length - 1].time)
  const divisions = Math.min(range === '7d' ? 7 : range === '15m' ? 5 : 6, Math.max(1, data.length - 1))
  const times =
    data.length === 1
      ? [start]
      : Array.from({ length: divisions + 1 }, (_, i) => start + ((end - start) * i) / divisions)
  const xFormat =
    end - start >= 86400000 * divisions
      ? day
      : end - start >= 86400000
        ? stampDate
        : end - start < 360000
          ? seconds
          : clock
  const count = data.filter((row) => traces.some((key) => row[key] != null)).length
  if (!count)
    return (
      <div className={large ? 'plot plot-large' : 'plot'}>
        <div className="flex h-full items-center justify-center gap-2 text-[13px] text-muted-foreground">
          {metric === 'latency' || metric === 'error_rate'
            ? 'Waiting for API traffic'
            : 'Waiting for a measurement'}
        </div>
      </div>
    )
  const tick = { fill: '#8c9aaf', fontSize: 11.5 }
  return (
    <div className={large ? 'plot plot-large' : 'plot'}>
      <ResponsiveContainer width="100%" height="100%" minWidth={0}>
        <AreaChart data={data} margin={{ top: 9, right: 13, left: 0, bottom: 0 }}>
          <defs>
            {traces.map((key) => (
              <linearGradient key={key} id={id + key} x1="0" y1="0" x2="0" y2="1">
                <stop
                  offset="0%"
                  stopColor={series[key].color}
                  stopOpacity={key === 'outbound' ? 0.38 : 0.32}
                />
                <stop offset="100%" stopColor={series[key].color} stopOpacity={0.015} />
              </linearGradient>
            ))}
          </defs>
          <CartesianGrid vertical={false} stroke="#2b3445" strokeDasharray="3 4" />
          <XAxis
            dataKey="time"
            type="number"
            domain={[start, end]}
            ticks={times}
            tick={tick}
            height={28}
            tickMargin={12}
            tickFormatter={(time) => xFormat.format(time)}
            tickLine={false}
            axisLine={false}
            minTickGap={12}
            interval="preserveStartEnd"
          />
          <YAxis
            tick={tick}
            width={43}
            tickLine={false}
            axisLine={false}
            tickMargin={10}
            ticks={ticks}
            domain={[0, ticks[4]]}
            interval={0}
            tickFormatter={(n) =>
              series[metric].unit === '%' ? n + '%' : Number(n.toPrecision(4)).toString()
            }
          />
          <Tooltip
            isAnimationActive={false}
            cursor={{ stroke: '#95a4bb', strokeDasharray: '3 3' }}
            content={({ active, payload }) => {
              if (!active || !payload?.length) return null
              const sample: Point = payload[0].payload
              return (
                <div className="rounded-md border bg-popover p-3 text-xs shadow-xl">
                  <div className="mb-2 text-muted-foreground">{stamp.format(sample.time)}</div>
                  {traces.map((key) => (
                    <div key={key} className="flex items-center gap-1.5 leading-5">
                      <i
                        className="size-2 rounded-full"
                        style={{ backgroundColor: series[key].color }}
                      />
                      {series[key].label}
                      <strong className="ml-auto pl-1 font-medium">
                        {formatValue(sample[key], key)} {sample[key] != null && series[key].unit}
                      </strong>
                    </div>
                  ))}
                </div>
              )
            }}
          />
          {traces.map((key) => (
            <Area
              key={key}
              type="monotone"
              dataKey={key}
              name={series[key].label}
              stroke={series[key].color}
              strokeWidth={2}
              fill={`url(#${id + key})`}
              isAnimationActive={false}
              dot={count < 3 ? { r: 3, strokeWidth: 1, fill: series[key].color } : false}
              activeDot={{ r: 4, stroke: '#121722', strokeWidth: 2 }}
            />
          ))}
        </AreaChart>
      </ResponsiveContainer>
    </div>
  )
}

function Stat({ metric, data }: { metric: ChartId; data: Point[] }) {
  const current = data[data.length - 1][metric]
  const initial = data[0][metric]
  const delta = current != null && initial ? Math.round(((current - initial) / initial) * 1000) / 10 : 0
  const Direction = delta > 0 ? ArrowUpRight : ArrowDownRight
  const unit = series[metric].unit
  if (metric === 'inbound') {
    return (
      <div className="net-stats">
        {(['inbound', 'outbound'] as const).map((key) => (
          <span key={key}>
            <i style={{ backgroundColor: series[key].color }} />
            {series[key].label}
            <b>{formatValue(data[data.length - 1][key], key)}</b> Mbps
          </span>
        ))}
      </div>
    )
  }
  const comparison = `${Math.abs(delta)}% ${delta > 0 ? 'higher' : 'lower'} than at the start of this range (${initial}${unit})`
  return (
    <div className="metric-stat">
      <strong>
        {formatValue(current, metric)}
        {current != null && (unit === '%' ? '%' : <small> {unit}</small>)}
      </strong>
      {delta !== 0 && (
        <Hint text={comparison}>
          <span
            tabIndex={0}
            aria-label={comparison}
            className={delta > 0 ? 'text-rose-400' : 'text-emerald-400'}
          >
            <Direction size={15} strokeWidth={2.2} />
            {Math.abs(delta).toFixed(1)}%
          </span>
        </Hint>
      )}
    </div>
  )
}

export default function Metrics({ data, range, onRange, mode = 'demo' }: ChartProps) {
  const [opened, setOpened] = useState<ChartId | null>(null)
  const timeline = useMemo(() => (mode === 'demo' ? data : withGaps(data)), [mode, data])
  const charts: readonly ChartId[] = mode === 'all' ? [...primary, 'disk', 'error_rate'] : primary
  if (!data.length)
    return (
      <div role="status" className="panel p-8 text-center text-muted-foreground">
        Waiting for the first reading…
      </div>
    )
  function title(metric: ChartId) {
    return metric === 'inbound' ? 'Network traffic' : series[metric].label
  }
  return (
    <div className="chart-grid">
      {charts.map((metric) => {
        const { icon: Icon, color } = series[metric]
        const expand = 'Expand ' + title(metric)
        return (
          <section key={metric} className="panel chart" aria-label={title(metric)}>
            <div className="flex items-center justify-between">
              <h2 className="flex items-center gap-2.5">
                <Icon size={18} color={color} />
                {title(metric)}
              </h2>
              <Hint text={expand}>
                <Button
                  variant="ghost"
                  size="icon-sm"
                  className="-mr-2 text-muted-foreground"
                  aria-label={expand}
                  onClick={() => setOpened(metric)}
                >
                  <Maximize2 className="size-[15px]" />
                </Button>
              </Hint>
            </div>
            <Stat metric={metric} data={data} />
            <Plot metric={metric} data={timeline} range={range} large={false} />
          </section>
        )
      })}
      {opened && (
        <Modal
          title={title(opened)}
          wide
          onClose={() => setOpened(null)}
          description={
            mode !== 'demo'
              ? info[opened]
              : opened === 'inbound'
                ? 'Simulated traffic summed across the selected servers, in Mbps.'
                : 'Simulated average across the selected servers. The change compares the latest reading to the start of this range.'
          }
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Stat metric={opened} data={data} />
            <TimeRange range={range} onRange={onRange} />
          </div>
          <Plot metric={opened} data={timeline} range={range} large />
          <div className="flex flex-wrap gap-5 text-sm text-muted-foreground">
            {(opened === 'inbound' ? (['inbound', 'outbound'] as const) : [opened]).map((key) => {
              const values = data.map((row) => row[key]).filter((n): n is number => n != null)
              if (!values.length) return <p key={key}>{series[key].label} · No readings</p>
              return (
                <p key={key}>
                  {series[key].label} · Min {formatValue(Math.min(...values), key)} {series[key].unit} ·
                  Max {formatValue(Math.max(...values), key)} {series[key].unit}
                </p>
              )
            })}
          </div>
        </Modal>
      )}
    </div>
  )
}
