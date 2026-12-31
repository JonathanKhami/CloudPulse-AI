import { Clock3 } from 'lucide-react'
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Choice } from '@/components/Controls'
import { Button } from '@/components/ui/button'
import { history, path, usePolling, windows, type Device, type Reading, type Period } from './model'

const labels = { '15m': '15 minutes', '1h': '1 hour', '24h': '24 hours', '7d': '7 days' }
const metrics = [
  ['cpu', 'CPU', '#579bff'],
  ['memory', 'Memory', '#36d7bc'],
  ['disk', 'Disk', '#f9b467'],
] as const
const axis = {
  tick: { fill: 'var(--color-muted-foreground)', fontSize: 11 },
  axisLine: false,
  tickLine: false,
  tickMargin: 8,
}
const clock = new Intl.DateTimeFormat(undefined, { hour: 'numeric', minute: '2-digit' })
const date = new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric' })
const percent = (n: number) => n.toLocaleString(undefined, { maximumFractionDigits: 1 }) + '%'

function Plot({ samples }: { samples: Reading[] }) {
  const rows = samples.map((row) => ({ ...row, time: Date.parse(row.time) }))
  const span = rows[rows.length - 1].time - rows[0].time
  const formatter = span > 86400000 ? date : clock
  return (
    <figure className="min-w-0" aria-label="CPU, memory and disk history">
      <div className="h-60">
        <ResponsiveContainer minWidth={0}>
          <LineChart data={rows} margin={{ top: 10, right: 12, left: 0, bottom: 0 }}>
            <CartesianGrid vertical={false} stroke="var(--color-input)" strokeDasharray="3 4" />
            <XAxis
              {...axis}
              dataKey="time"
              type="number"
              scale="time"
              minTickGap={20}
              domain={span ? ['dataMin', 'dataMax'] : [rows[0].time - 60000, rows[0].time + 60000]}
              tickFormatter={(value) => formatter.format(value)}
            />
            <YAxis {...axis} domain={[0, 100]} width={46} unit="%" tickCount={5} />
            <Tooltip
              isAnimationActive={false}
              labelFormatter={(value) => new Date(Number(value)).toLocaleString()}
              formatter={(value) => percent(Number(value))}
              contentStyle={{
                background: 'var(--color-popover)',
                border: '1px solid var(--color-input)',
                borderRadius: 8,
                fontSize: 12,
              }}
            />
            {metrics.map(([key, label, color]) => (
              <Line
                key={key}
                dataKey={key}
                name={label}
                stroke={color}
                strokeWidth={2}
                isAnimationActive={false}
                dot={rows.length < 15 ? { r: 3, fill: color } : false}
              />
            ))}
          </LineChart>
        </ResponsiveContainer>
      </div>
      <figcaption className="text-xs text-muted-foreground">
        {rows.length} {rows.length === 1 ? 'point' : 'points'} shown · Local time
      </figcaption>
    </figure>
  )
}

type Props = {
  device: Device
  period: Period
  setPeriod: (value: Period) => void
  revision: number
  refresh: () => void
}

export default function History({ device, period, setPeriod, revision, refresh }: Props) {
  const result = usePolling(path + '/' + device.id + '/history?window=' + period, history, revision)
  const samples =
    result?.data?.device.id === device.id && result.data.window === period
      ? result.data.samples
      : undefined
  return (
    <>
      <dl className="grid grid-cols-3 gap-2 sm:gap-3" aria-label="Last reported usage">
        {metrics.map(([key, label, color]) => (
          <div key={key} className="rounded-lg border bg-background/40 p-2 sm:p-4">
            <dt className="flex items-center gap-1.5 text-xs text-muted-foreground sm:text-sm">
              <i className="size-2 rounded-full" style={{ background: color }} />
              {label}
            </dt>
            <dd className="mt-1 text-lg font-semibold tracking-tight tabular-nums sm:text-2xl">
              {device.latest ? percent(device.latest[key]) : '—'}
            </dd>
          </div>
        ))}
      </dl>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2>Usage history</h2>
        <Choice
          name="Time range"
          value={period}
          choices={windows}
          icon={Clock3}
          label={(key) => labels[key]}
          onChange={setPeriod}
        />
      </div>
      {!result ? (
        <p role="status" className="py-16 text-center text-muted-foreground">
          Loading readings…
        </p>
      ) : !samples ? (
        <div role="alert" className="grid justify-items-center gap-3 py-12">
          History unavailable
          <Button variant="outline" onClick={refresh}>
            Retry
          </Button>
        </div>
      ) : samples.length ? (
        <Plot samples={samples} />
      ) : (
        <div className="grid justify-items-center gap-2 rounded-lg border border-dashed px-4 py-14 text-center">
          <h2>
            {device.status === 'pending' ? 'Waiting for the first reading' : 'No readings in this range'}
          </h2>
          <p className="max-w-sm text-[13px] leading-relaxed text-muted-foreground">
            {device.status === 'pending'
              ? 'Start the agent on this computer. If you lost the token, revoke access and register a new name.'
              : period !== '7d'
                ? 'Try a longer time range to find earlier readings.'
                : 'Readings are available for seven days.'}
          </p>
        </div>
      )}
    </>
  )
}
