import { useState } from 'react'
import {
  Area,
  Bar,
  BarChart,
  CartesianGrid,
  ComposedChart,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { ArrowUpRight, ChevronRight, Info } from 'lucide-react'
import { Hint, Modal } from '@/components/Controls'
import { Button } from '@/components/ui/button'
import {
  dateLabel,
  dateRange,
  daysCovered,
  seriesFor,
  shortUsd,
  usd,
  type Period,
  type Report,
  type Forecast,
} from './model'

const axis = { axisLine: false, tickLine: false, tick: { fontSize: 11, fill: '#99a9c0' }, tickMargin: 9 }
const grid = <CartesianGrid vertical={false} stroke="#2a3546" strokeDasharray="3 4" />
const currencyAxis = <YAxis {...axis} tickFormatter={shortUsd} width={57} tickCount={5} />
const cursor = { fill: '#98b8ff14', stroke: '#466593', strokeOpacity: 0.4 }

export function Spend({
  data,
  period,
  onPeriod,
  filter,
}: {
  data: Report
  period: Period
  onPeriod: (p: Period) => void
  filter: (s: string) => void
}) {
  const { rows, series } = seriesFor(data, period)
  const [showAll, setAll] = useState(false)
  const maximum = Math.max(...data.breakdown.map((r) => Math.abs(Number(r.cost))), 0.01)
  const sorted = [...data.breakdown].sort((a, b) => Math.abs(Number(b.cost)) - Math.abs(Number(a.cost)))
  return (
    <div className="cost-plots">
      <section className="panel cost-plot" aria-label="Spend over time">
        <div className="cost-row">
          <h2>Spend over time</h2>
          <div className="cost-segment" role="group" aria-label="Group spending">
            {(['daily', 'monthly'] as const).map((p) => (
              <button key={p} aria-pressed={p === period} onClick={() => onPeriod(p)}>
                {p === 'daily' ? 'Daily' : 'Monthly'}
              </button>
            ))}
          </div>
        </div>
        <div className="cost-chart">
          <ResponsiveContainer width="100%" height="100%" minWidth={0} debounce={50}>
            <BarChart
              data={rows}
              stackOffset="sign"
              barCategoryGap="18%"
              margin={{ top: 8, right: 8, left: -5, bottom: 0 }}
            >
              {grid}
              <XAxis {...axis} dataKey="date" minTickGap={28} tickFormatter={(d) => dateLabel(d)} />
              {currencyAxis}
              <Tooltip
                cursor={cursor}
                isAnimationActive={false}
                content={({ active, payload }) => {
                  if (!active || !payload?.length) return null
                  const item = payload[0].payload
                  return (
                    <div className="cost-tooltip">
                      <strong>{dateLabel(item.date, true)}</strong>
                      {series.map((s) => (
                        <div key={s.key}>
                          <i style={{ background: s.color }} />
                          <span>{s.name}</span>
                          <b>{item[s.key] === null ? '—' : usd(item[s.key])}</b>
                        </div>
                      ))}
                      <div className="mt-2 border-t pt-2">
                        Total <b>{usd(item.total)}</b>
                      </div>
                    </div>
                  )
                }}
              />
              {series.map((s, index) => (
                <Bar
                  key={s.key}
                  dataKey={s.key}
                  name={s.name}
                  stackId="cost"
                  fill={s.color}
                  isAnimationActive={false}
                  maxBarSize={78}
                  radius={index === series.length - 1 && rows.length < 46 ? [3, 3, 0, 0] : 0}
                />
              ))}
            </BarChart>
          </ResponsiveContainer>
        </div>
        <p className="cost-caption">
          {period === 'daily' ? 'Daily' : 'Monthly'} totals in USD · {dateRange(data.start, data.end)}
        </p>
      </section>
      <section className="panel cost-mix" aria-label="Spend by service">
        <div className="cost-row">
          <h2>Spend by service</h2>
          <Hint text="Select a service to filter this report. Bar lengths compare absolute charges, including credits.">
            <button aria-label="About service spending">
              <Info size={15} />
            </button>
          </Hint>
        </div>
        <div className="cost-bars">
          {sorted.slice(0, showAll ? undefined : 5).map((r, i) => {
            const selected = data.service === r.service
            const color = series.find((s) => s.names.includes(r.service))?.color
            return (
              <button
                key={r.service}
                onClick={() => filter(selected ? '' : r.service)}
                aria-label={(selected ? 'Clear filter for ' : 'Filter by ') + r.service}
              >
                <span className="flex min-w-0 items-center gap-2">
                  <i style={{ background: color }} />
                  <span className="truncate">{r.service}</span>
                </span>
                <b>{usd(r.cost)}</b>
                <ChevronRight size={14} />
                <span className="cost-track">
                  <span
                    style={{
                      background: color,
                      width: (Math.abs(Number(r.cost)) / maximum) * 100 + '%',
                    }}
                  />
                </span>
                {i === 4 && sorted.length > 5 && (
                  <span className="sr-only">Additional services grouped on chart</span>
                )}
              </button>
            )
          })}
          {sorted.length > 5 && (
            <Button variant="ghost" size="sm" onClick={() => setAll(!showAll)}>
              {showAll ? 'Show top five' : 'Show all ' + sorted.length + ' services'}
            </Button>
          )}
        </div>
        <div className="cost-row cost-total">
          <span>Total spend</span>
          <strong>{usd(data.total)}</strong>
        </div>
      </section>
    </div>
  )
}

export function ForecastDialog({ forecast: f, close }: { forecast: Forecast; close: () => void }) {
  const rows = [
    ...f.backtest.map((p) => ({ date: p.date, observed: Number(p.actual), held: Number(p.predicted) })),
    ...f.predictions.map((p) => ({ date: p.date, next: Number(p.cost) })),
  ]
  return (
    <Modal
      wide
      title="Seven-day spend forecast"
      description={dateRange(f.predictions[0].date, f.predictions.at(-1)!.date) + ' · USD'}
      onClose={close}
    >
      <div className="cost-forecast">
        <div className="cost-row">
          <div>
            <strong>{usd(f.cost)}</strong>
            <p>Estimated next seven days</p>
          </div>
          <div>
            <strong>{usd(f.mae)}</strong>
            <p>Mean absolute daily error</p>
          </div>
        </div>
        <div className="cost-chart">
          <ResponsiveContainer width="100%" height="100%" minWidth={0}>
            <ComposedChart data={rows} margin={{ top: 10, right: 15, left: -4 }}>
              {grid}
              {currencyAxis}
              <XAxis {...axis} dataKey="date" minTickGap={17} tickFormatter={(d) => dateLabel(d)} />
              <Tooltip
                cursor={cursor}
                formatter={(v) => usd(Number(v))}
                labelFormatter={(d) => dateLabel(String(d), true)}
                contentStyle={{ borderColor: '#354259', borderRadius: 8, background: '#131d2b' }}
              />
              <Area
                isAnimationActive={false}
                dataKey="observed"
                name="Actual"
                stroke="#639dff"
                fill="#538cfb22"
                strokeWidth={2}
                dot={{ r: 3 }}
              />
              <Line
                isAnimationActive={false}
                dataKey="held"
                name="Prior forecast"
                stroke="#b097ff"
                strokeDasharray="4 4"
                strokeWidth={2}
                dot={{ r: 2 }}
              />
              <Line
                isAnimationActive={false}
                dataKey="next"
                name="Next seven days"
                stroke="#39d6bc"
                strokeWidth={2}
                dot={{ r: 3 }}
              />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
        <div className="flex flex-wrap gap-x-5 gap-y-1 text-xs">
          <span className="text-blue-400">● Actual</span>
          <span className="text-violet-400">● Prior forecast</span>
          <span className="text-teal-300">● Next seven days</span>
        </div>
        <p>
          Each estimate averages the previous four matching weekdays. To check accuracy, the model uses
          the 28 days before the last recorded week to predict that week, then compares each prediction
          with actual spend.
        </p>
        <p>Changes in prices, deployments and unusual credits may make the next week different.</p>
      </div>
    </Modal>
  )
}

export function Summary({ data }: { data: Report }) {
  const [open, setOpen] = useState(false)
  const span = daysCovered(data)
  const canEstimate = span >= 14 && data.resources.some((r) => r.days === span)
  const count = data.resources.filter((r) => r.underused).length
  return (
    <div className="cost-kpis">
      <div className="panel">
        <span>Total spend</span>
        <strong title={usd(data.total)}>{usd(data.total)}</strong>
        <small>
          {data.breakdown.length} {data.breakdown.length === 1 ? 'service' : 'services'} · USD
        </small>
      </div>
      <div className="panel">
        <span>Daily average</span>
        <strong>{data.daily.length ? usd(Number(data.total) / data.daily.length) : '—'}</strong>
        <small>
          {data.daily.length} recorded {data.daily.length === 1 ? 'day' : 'days'}
        </small>
      </div>
      <div className="panel">
        <span>Potential savings</span>
        <strong className="text-emerald-400">{canEstimate ? usd(data.savings) : '—'}</strong>
        <small>
          {canEstimate
            ? count + (count === 1 ? ' candidate' : ' candidates') + ' · 30% scenario'
            : data.resources.length
              ? 'Needs complete history'
              : 'No utilization data'}
        </small>
      </div>
      <button
        className="panel"
        disabled={!data.forecast}
        onClick={() => setOpen(true)}
        aria-label="View seven-day spend forecast"
      >
        <span>7-day forecast {data.forecast && <ArrowUpRight size={17} />}</span>
        <strong>{data.forecast ? usd(data.forecast.cost) : '—'}</strong>
        <small>{data.forecast ? 'View forecast accuracy' : 'Needs 35 complete days'}</small>
      </button>
      {open && data.forecast && <ForecastDialog forecast={data.forecast} close={() => setOpen(false)} />}
    </div>
  )
}
