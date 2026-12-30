import { useId } from 'react'
import { Activity, CalendarDays, TrendingUp } from 'lucide-react'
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
import { Choice } from '@/components/Controls'
import { day } from '@/lib/dates'
import { measure, metrics, series, type Metric, type Report } from './model'

const blue = '#579bff'
const teal = '#36d7bc'
const amber = '#f9b467'
const tick = { fill: 'var(--color-muted-foreground)', fontSize: 11 }
const axis = { axisLine: false, tickLine: false, tickMargin: 9, tick }
const dates = { ...axis, dataKey: 'date', tickFormatter: (value: string) => day(value), minTickGap: 16 }
const grid = <CartesianGrid vertical={false} stroke="var(--color-input)" strokeDasharray="3 4" />

function Trend({ data, metric }: { data: Report; metric: Metric }) {
  const id = useId()
  const rows = series(data, metric)
  if (!rows.some((row) => row.actual !== null))
    return <div className="ar-plot ar-empty">No measurements for this metric</div>
  const unit = metric === 'latency' ? ' ms' : '%'
  const backtest = data.forecast.metric === metric && data.forecast.backtest
  const dots = rows.length < 8 || rows.some((row) => row.actual === null && row.future === null)
  return (
    <div className="ar-plot">
      <ResponsiveContainer minWidth={0}>
        <ComposedChart data={rows} margin={{ top: 8, right: 10, bottom: 0, left: 0 }}>
          <defs>
            <linearGradient id={id} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={blue} stopOpacity={0.26} />
              <stop offset="100%" stopColor={blue} stopOpacity={0.02} />
            </linearGradient>
          </defs>
          {grid}
          <XAxis {...dates} />
          <YAxis
            {...axis}
            width={48}
            unit={unit === '%' ? '%' : ''}
            tickCount={5}
            domain={[0, 'auto']}
          />
          <Tooltip
            isAnimationActive={false}
            cursor={{ stroke: 'var(--color-muted-foreground)', strokeDasharray: '3 4' }}
            content={({ active, payload }) => {
              if (!active || !payload?.length) return null
              const row: (typeof rows)[number] = payload[0].payload
              return (
                <div className="ar-tip">
                  <p>
                    {day(row.date, true)}
                    {row.partial ? ' · Partial day' : ''}
                  </p>
                  {row.actual !== null ? (
                    <span>
                      Actual <b>{measure(row.actual, unit)}</b>
                    </span>
                  ) : (
                    <span>
                      Forecast <b>{measure(row.future, unit)}</b>
                    </span>
                  )}
                  {row.predicted !== undefined && (
                    <span>
                      Backtest <b>{measure(row.predicted, unit)}</b>
                    </span>
                  )}
                </div>
              )
            }}
          />
          <Area
            dataKey="actual"
            name="Actual"
            isAnimationActive={false}
            type="linear"
            stroke={blue}
            strokeWidth={2}
            fill={'url(#' + id + ')'}
            dot={dots ? { r: 2, fill: blue } : false}
          />
          <Line
            dataKey="predicted"
            name="Backtest"
            isAnimationActive={false}
            stroke={amber}
            strokeWidth={2.2}
            strokeDasharray="3 3"
            dot={backtest && backtest.length === 1 ? { r: 2.5, fill: amber } : false}
          />
          <Line
            dataKey="future"
            name="Forecast"
            isAnimationActive={false}
            stroke={teal}
            strokeWidth={2.2}
            strokeDasharray="6 4"
            dot={false}
          />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  )
}

function Incidents({ data }: { data: Report }) {
  const { daily, summary } = data
  const peak = daily.reduce((top, d) => (d.incidents > top.incidents ? d : top), daily[0])
  const active = daily.filter((d) => d.incidents > 0).length
  return (
    <section className="panel ar-chart">
      <div className="ar-row">
        <h2>
          <Activity size={17} color="#b19afc" />
          Incident frequency
        </h2>
      </div>
      <div className="ar-key">
        <span>
          <i className="ar-column" />
          New incidents per day
        </span>
      </div>
      {summary.incidents ? (
        <div className="ar-plot">
          <ResponsiveContainer minWidth={0}>
            <BarChart data={daily} margin={{ top: 8, right: 6, left: 0, bottom: 0 }}>
              {grid}
              <XAxis {...dates} />
              <YAxis {...axis} width={24} allowDecimals={false} tickCount={5} />
              <Tooltip
                isAnimationActive={false}
                cursor={{ fill: '#a288ff1f' }}
                content={({ active, payload }) => {
                  if (!active || !payload?.length) return null
                  const item: Report['daily'][number] = payload[0].payload
                  return (
                    <div className="ar-tip">
                      <p>
                        {day(item.date, true)}
                        {item.partial ? ' · Partial day' : ''}
                      </p>
                      <span>
                        Detected <b>{item.incidents}</b>
                      </span>
                      <span>
                        Resolved by period end <b>{item.resolved}</b>
                      </span>
                    </div>
                  )
                }}
              />
              <Bar
                dataKey="incidents"
                name="Incidents"
                fill="#9b85f6"
                maxBarSize={26}
                radius={[3, 3, 0, 0]}
                isAnimationActive={false}
              />
            </BarChart>
          </ResponsiveContainer>
        </div>
      ) : (
        <div className="ar-plot ar-empty">
          <CalendarDays size={21} />
          No recorded incidents in this period
        </div>
      )}
      <div className="ar-foot">
        {summary.incidents > 0 && (
          <span>
            Peak of <b>{peak.incidents}</b> on {day(peak.date)}
          </span>
        )}
        <span>
          {active} of {daily.length} {daily.length === 1 ? 'day' : 'days'} with incidents
        </span>
      </div>
    </section>
  )
}

export function Charts({
  data,
  metric,
  select,
}: {
  data: Report
  metric: Metric
  select: (metric: Metric) => void
}) {
  const forecast = data.forecast.metric === metric ? data.forecast : null
  const last = forecast?.predictions.at(-1)
  return (
    <div className="ar-graphs">
      <section className="panel ar-chart">
        <div className="ar-row">
          <h2>
            <TrendingUp size={17} color={blue} />
            Performance trends
          </h2>
          <Choice
            name="Performance metric"
            choices={Object.keys(metrics) as Metric[]}
            value={metric}
            onChange={select}
            label={(key) => metrics[key]}
          />
        </div>
        <div className="ar-key">
          <span>
            <i style={{ borderColor: blue }} />
            Actual
          </span>
          {!!forecast?.backtest.length && (
            <span>
              <i style={{ borderColor: amber, borderStyle: 'dashed' }} />
              Backtest
            </span>
          )}
          {last && (
            <span>
              <i style={{ borderColor: teal, borderStyle: 'dashed' }} />
              Forecast
            </span>
          )}
          <span>
            Period average <b>{measure(data.summary[metric], metric === 'latency' ? ' ms' : '%')}</b>
          </span>
        </div>
        <Trend data={data} metric={metric} />
        <div className="ar-foot">
          {last && (
            <span>
              {day(last.date)} forecast <b style={{ color: teal }}>{measure(last.predicted)}</b>
            </span>
          )}
          {forecast && forecast.mae !== null && (
            <span>
              Mean absolute error <b>{measure(forecast.mae, ' pp')}</b>
            </span>
          )}
          {forecast && !last && (
            <span>{forecast.reason || 'More complete days are needed to forecast usage.'}</span>
          )}
          {!forecast && <span>Choose CPU, memory or disk usage to explore forecasts.</span>}
        </div>
      </section>
      <Incidents data={data} />
    </div>
  )
}
