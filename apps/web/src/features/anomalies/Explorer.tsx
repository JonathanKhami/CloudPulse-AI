import { useId, useState } from 'react'
import { ChevronLeft, ChevronRight, Filter as FilterIcon, RotateCcw } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Choice } from '@/components/Controls'
import { signals } from '@/features/operations/model'
import {
  filters,
  matches,
  features,
  flagged,
  timeLabel,
  type Filter,
  type Metric,
  type Reading,
} from './model'

function value(n: number | null, key: Metric) {
  return n === null ? '—' : Number(n.toFixed(2)) + (key === 'latency' ? ' ms' : '%')
}

function Details({ row, inputs }: { row: Reading; inputs: Metric[] }) {
  const { point: p, label, scenario, rule_alert } = row
  const lead = p.deviations[0]
  return (
    <section className="panel anomaly-details">
      <div className="anomaly-row">
        <h2>Reading details</h2>
        <time dateTime={p.time}>
          {timeLabel(p.time, label !== undefined)}
          {label !== undefined ? ' UTC' : ''}
        </time>
      </div>
      <div className="anomaly-value">
        <strong>{p.score?.toFixed(3) ?? '—'}</strong>
        <span className={'anomaly-badge anomaly-' + p.severity}>{p.severity}</span>
      </div>
      {label !== undefined && (
        <div className="anomaly-fault">
          <strong>{scenario}</strong>
          <span>
            {label ? 'Injected fault' : 'Healthy'} · {rule_alert ? 'Rule alert' : 'No rule alert'}
          </span>
        </div>
      )}
      <div className="anomaly-measures">
        {features.map((key) => {
          const { short, icon: Icon } = signals[key]
          return (
            <div key={key} className={key === lead?.feature ? 'anomaly-lead' : ''}>
              <Icon size={15} />
              {short}
              <strong>{value(p.readings[key], key)}</strong>
            </div>
          )
        })}
      </div>
      <p className="anomaly-caption">
        {lead ? (
          <>
            <b>{signals[lead.feature].short}</b> had the largest relative change. The training median was{' '}
            {value(lead.median, lead.feature)}. The middle 90% ranged from{' '}
            {value(lead.low, lead.feature)} to {value(lead.high, lead.feature)}.
          </>
        ) : p.score === null ? (
          'A required reading is missing. No score was assigned.'
        ) : (
          'The available model inputs match their training medians.'
        )}
      </p>
      {inputs.length < features.length && (
        <p className="anomaly-caption">Scored using {inputs.map((f) => signals[f].short).join(', ')}.</p>
      )}
    </section>
  )
}

type Props = { rows: Reading[]; threshold: number; replay: boolean; features: Metric[] }
type ChartProps = Omit<Props, 'features'> & { index: number; choose: (i: number) => void }

// The horizontal axis is sample order. Break the line across gaps in collection.
function Timeline({ rows, threshold, replay, index, choose }: ChartProps) {
  const id = useId()
  const scores = rows.flatMap((r) => r.point.score ?? [])
  const low = Math.max(0, Math.floor((Math.min(threshold, ...scores) - 0.025) * 10) / 10)
  const high = Math.min(1, Math.ceil((Math.max(threshold, ...scores) + 0.025) * 10) / 10)
  const x = (i: number) => (rows.length === 1 ? 50 : (100 * i) / (rows.length - 1))
  const y = (n: number) => (100 * (high - n)) / (high - low)
  const ticks = Array.from({ length: 5 }, (_, i) => low + ((high - low) * i) / 4)
  const times = Array.from({ length: Math.min(rows.length, 5) }, (_, i) =>
    Math.round((i * (rows.length - 1)) / Math.min(4, Math.max(1, rows.length - 1))),
  )
  const segments: string[][] = []
  let last = 0
  for (const [i, { point: p }] of rows.entries()) {
    if (p.score === null) {
      last = 0
      continue
    }
    const time = Date.parse(p.time)
    if (!last || time - last > 15000) segments.push([])
    segments.at(-1)!.push(x(i) + ',' + y(p.score))
    last = time
  }
  const current = rows[index].point
  return (
    <div className="anomaly-chart">
      <div className="anomaly-plot">
        {ticks.map((tick, i) => (
          <div key={i} className="anomaly-grid" style={{ top: y(tick) + '%' }}>
            <span>{tick.toFixed(2)}</span>
          </div>
        ))}
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
          <defs>
            <linearGradient id={id} x1="0" y1="0" x2="0" y2="1">
              <stop stopColor="#398cff" stopOpacity=".32" />
              <stop offset="1" stopColor="#398cff" stopOpacity=".018" />
            </linearGradient>
          </defs>
          {rows.map(
            ({ label }, i) =>
              label && (
                <rect
                  key={i}
                  x={x(i) - 50 / (rows.length - 1)}
                  width={100 / (rows.length - 1) + 0.02}
                  height="100"
                  fill="#be8bff"
                  opacity=".14"
                />
              ),
          )}
          {segments.map((segment, i) => (
            <g key={i}>
              <polygon
                points={[
                  segment[0].split(',')[0] + ',100',
                  ...segment,
                  segment.at(-1)!.split(',')[0] + ',100',
                ].join(' ')}
                fill={'url(#' + id + ')'}
              />
              <polyline
                points={segment.join(' ')}
                stroke="#5b9ffd"
                strokeWidth="2"
                strokeLinejoin="round"
                vectorEffect="non-scaling-stroke"
                fill="none"
              />
            </g>
          ))}
        </svg>
        <div className="anomaly-cut" style={{ top: y(threshold) + '%' }} />
        {rows.map(
          ({ point }, i) =>
            point.score !== null &&
            (flagged(point) || rows.length < 10) && (
              <i
                key={point.time}
                className={'anomaly-dot anomaly-' + point.severity}
                style={{ top: y(point.score) + '%', left: x(i) + '%' }}
              />
            ),
        )}
        <div className="anomaly-cursor" style={{ left: x(index) + '%' }}>
          {current.score !== null && <i style={{ top: y(current.score) + '%' }} />}
        </div>
        <input
          type="range"
          aria-label="Inspect reading"
          min={0}
          max={rows.length - 1}
          value={index}
          aria-valuetext={
            timeLabel(current.time, replay) +
            ' · ' +
            current.severity +
            ' · ' +
            (current.score?.toFixed(3) ?? 'no score')
          }
          disabled={rows.length === 1}
          onChange={(e) => choose(e.target.valueAsNumber)}
        />
      </div>
      <div className="anomaly-times">
        {times.map((i) => (
          <span key={i}>{timeLabel(rows[i].point.time, replay)}</span>
        ))}
      </div>
    </div>
  )
}

export function Explorer({ rows, threshold, replay, features: inputs }: Props) {
  const [filter, setFilter] = useState<Filter>('All readings')
  const [pinned, pin] = useState<string | null>(null)
  const selected = rows.filter((r) => matches(r, filter))
  const choices = replay ? filters : filters.slice(0, 2)
  const top = selected.reduce<Reading | undefined>(
    (prev, r) => (!prev || (r.point.score ?? 0) > (prev.point.score ?? 0) ? r : prev),
    undefined,
  )
  const picked = selected.find((r) => r.point.time === pinned)
  const current = picked ?? (replay ? top : selected.at(-1))
  const index = current ? selected.indexOf(current) : -1
  function step(by: number) {
    const next = (index + by + selected.length) % selected.length
    pin(selected[next].point.time)
  }
  return (
    <div className="anomaly-explore">
      <section className="panel anomaly-score">
        <div className="anomaly-row">
          <h2>Anomaly score</h2>
          <Choice
            name="Inspect"
            choices={choices}
            value={filter}
            icon={FilterIcon}
            onChange={(key) => {
              setFilter(key)
              pin(null)
            }}
          />
        </div>
        <div className="anomaly-key">
          <span>
            <i />
            Isolation Forest
          </span>
          <span>
            <i />
            Cutoff {threshold.toFixed(3)}
          </span>
          {replay && (
            <span>
              <i />
              Injected fault
            </span>
          )}
          <span className="anomaly-flag-key">
            <i />
            Flagged
          </span>
        </div>
        {current ? (
          <>
            <Timeline
              rows={rows}
              threshold={threshold}
              replay={replay}
              index={rows.indexOf(current)}
              choose={(i) => {
                // Keep arrow keys and pointer jumps inside the selected subset.
                const currentIndex = rows.indexOf(current)
                const candidate =
                  i > currentIndex
                    ? (rows.find((r, n) => n >= i && matches(r, filter)) ?? selected.at(-1))
                    : (rows
                        .slice(0, i + 1)
                        .reverse()
                        .find((r) => matches(r, filter)) ?? selected[0])
                if (candidate) pin(candidate.point.time)
              }}
            />
            <div className="anomaly-row anomaly-inspect">
              <div>
                <Button
                  variant="outline"
                  size="icon-sm"
                  aria-label="Previous reading"
                  disabled={selected.length <= 1}
                  onClick={() => step(-1)}
                >
                  <ChevronLeft />
                </Button>
                <span>
                  {index + 1} of {selected.length}
                </span>
                <Button
                  variant="outline"
                  size="icon-sm"
                  aria-label="Next reading"
                  disabled={selected.length <= 1}
                  onClick={() => step(1)}
                >
                  <ChevronRight />
                </Button>
              </div>
              {picked || filter !== 'All readings' ? (
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => {
                    pin(null)
                    setFilter('All readings')
                  }}
                >
                  <RotateCcw />
                  {replay ? 'Highest score' : 'Follow latest'}
                </Button>
              ) : (
                <span>{replay ? 'Highest score selected' : 'Following latest'}</span>
              )}
            </div>
            <p className="anomaly-caption">
              Select a point or use the arrow keys to inspect a reading.{' '}
              {replay ? 'Times are UTC.' : 'Times are local.'}
            </p>
          </>
        ) : (
          <p className="anomaly-caption my-auto py-12">
            No flags in this window. Choose All readings to explore the scores.
          </p>
        )}
      </section>
      {current && <Details row={current} inputs={inputs} />}
    </div>
  )
}
