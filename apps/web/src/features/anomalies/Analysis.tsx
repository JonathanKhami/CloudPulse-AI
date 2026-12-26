import { useEffect, useState } from 'react'
import {
  ArrowRight,
  BookOpen,
  ChartNoAxesColumn,
  Cpu,
  Database,
  FlaskConical,
  HardDrive,
  Laptop,
  ScanLine,
  Timer,
  TriangleAlert,
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Modal } from '@/components/Controls'
import { signals } from '@/features/operations/model'
import {
  localReport,
  evaluation,
  localDate,
  timeLabel,
  flagged,
  type Evaluation,
  type LocalReport,
} from './model'
import { Explorer } from './Explorer'
import './analysis.css'

type View = 'local' | 'evaluation'

function ReadingGuide({ close }: { close: () => void }) {
  return (
    <Modal
      title="How to read the results"
      description="Isolation Forest · local analysis and synthetic evaluation"
      onClose={close}
    >
      <section className="space-y-3 text-sm leading-relaxed text-muted-foreground">
        <h2>What does a score mean?</h2>
        <p>
          Isolation Forest learns which combinations of readings are unusual. Higher scores mean more
          unusual activity. A score of 0.7 does not mean a 70% chance of failure.
        </p>
        <p>
          The cutoff comes from the top 2% of training scores. Above it, a reading gets a warning. A
          score at least 0.05 above it is marked critical. These labels never open incidents.
        </p>
        <h2>What changed?</h2>
        <p>
          Compare a reading with its training median and the middle 90% of readings. The largest relative
          differences are clues for investigation. They cannot prove a cause.
        </p>
        <h2>How do the detectors compare?</h2>
        <p>
          The replay checks both detectors every five seconds. A fault is an injected problem. A rule
          alert means a default incident was active. A model flag means warning or critical.
        </p>
        <p>
          Precision measures how many flags were correct. Recall measures how many faults were caught. F1
          is their harmonic mean. A miss is an undetected fault. A false alarm is a flag on a healthy
          reading.
        </p>
      </section>
    </Modal>
  )
}

function Comparison({ data }: { data: Evaluation }) {
  const { points, model, rules } = data
  const faultCount = points.filter((p) => p.label).length
  return (
    <>
      <section className="panel anomaly-compare">
        <div className="anomaly-row anomaly-head">
          <h2>Detector comparison</h2>
          <span className="anomaly-badge anomaly-synthetic">
            <FlaskConical size={14} />
            Synthetic evaluation
          </span>
        </div>
        <p className="anomaly-caption">
          Both detectors saw the same {points.length} test readings, including {faultCount} with injected
          faults.
        </p>
        <div className="anomaly-table" role="table" aria-label="Detector comparison">
          <div className="anomaly-tr anomaly-th" role="row">
            {['Detector', 'Precision', 'Recall', 'F1 score', 'Caught', 'Missed', 'False alarms'].map(
              (s) => (
                <span role="columnheader" key={s}>
                  {s}
                </span>
              ),
            )}
          </div>
          {(
            [
              ['Isolation Forest', model],
              ['Default rules', rules],
            ] as const
          ).map(([name, values]) => (
            <div className="anomaly-tr" role="row" key={name}>
              <div role="rowheader">
                <i />
                {name}
              </div>
              {(['precision', 'recall', 'f1'] as const).map((key) => (
                <div key={key} role="cell">
                  <span className="anomaly-small">{key === 'f1' ? 'F1 score' : key}</span>
                  <strong>{(values[key] * 100).toFixed(2)}%</strong>
                  <div className="anomaly-bar">
                    <i style={{ width: values[key] * 100 + '%' }} />
                  </div>
                </div>
              ))}
              <div role="cell">
                <span className="anomaly-small">Caught</span>
                {values.tp}
              </div>
              <div role="cell">
                <span className="anomaly-small">Missed</span>
                {values.fn}
              </div>
              <div role="cell">
                <span className="anomaly-small">False alarms</span>
                {values.fp}
              </div>
            </div>
          ))}
        </div>
        <div className="anomaly-foot">
          <span>
            <Database size={14} />
            Trained on {data.training_count} earlier readings
          </span>
          <span>
            <Timer size={14} />
            {data.test_start.slice(0, 10)} · {timeLabel(data.test_start, true)} –{' '}
            {timeLabel(data.test_end, true)} UTC
          </span>
          <span>Seed {data.seed}</span>
        </div>
      </section>
      <Explorer rows={points} threshold={data.threshold} replay features={data.features} />
    </>
  )
}

function Disk({ data }: { data: LocalReport }) {
  const disk = data.forecast
  const description = {
    insufficient: 'Gathering history',
    uncertain: 'Uncertain trend',
    stable: 'No sustained rise',
    reached: 'Threshold reached',
    forecast: 'Estimated crossing',
  }
  return (
    <section className="panel anomaly-disk">
      <div className="anomaly-row">
        <h2>
          <HardDrive size={17} />
          Disk forecast
        </h2>
        <span className={'anomaly-badge ' + (disk.status === 'reached' ? 'anomaly-warning' : '')}>
          {description[disk.status]}
        </span>
      </div>
      <div className="anomaly-row anomaly-capacity">
        <span>{disk.current === null ? '—' : disk.current.toFixed(1) + '%'} used</span>
        <span>
          {disk.threshold}% threshold{!data.disk_rule_enabled && ' · Alert disabled'}
        </span>
      </div>
      <div className="anomaly-meter">
        <i style={{ width: (disk.current ?? 0) + '%' }} />
        <b style={{ left: disk.threshold + '%' }} />
      </div>
      {disk.estimated_at && <strong className="anomaly-date">{localDate(disk.estimated_at)}</strong>}
      <p className="anomaly-caption">{disk.reason}</p>
      <div className="anomaly-foot">
        <span>{disk.observed_hours.toFixed(1)} h observed</span>
        {disk.daily_change !== null && <span>Change {disk.daily_change.toFixed(2)} pp/day</span>}
        {disk.validated_error !== null && (
          <span>Validation error {disk.validated_error.toFixed(2)} pp</span>
        )}
      </div>
    </section>
  )
}

function Live({ data, compare }: { data: LocalReport; compare: () => void }) {
  const latest = data.points.at(-1)
  const [now, setNow] = useState(Date.now)
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 5000)
    return () => window.clearInterval(timer)
  }, [])
  const stale = data.last_sample && now - Date.parse(data.last_sample) >= 15_000
  return (
    <>
      {stale && data.last_sample && (
        <p role="alert" className="anomaly-notice">
          <TriangleAlert size={16} />
          Readings are stale. Last saved {localDate(data.last_sample)}.
        </p>
      )}
      <div className="anomaly-live">
        <section className="panel anomaly-baseline">
          <div className="anomaly-row">
            <h2>
              <ScanLine size={17} />
              Isolation Forest
            </h2>
            <span className="anomaly-badge">
              <Laptop size={14} />
              Local host
            </span>
          </div>
          {latest && data.train_start && data.train_end ? (
            <>
              <div className="anomaly-counts">
                <div>
                  <span>Latest score</span>
                  <strong>{latest.score?.toFixed(3) ?? '—'}</strong>
                </div>
                <div>
                  <span>Flagged</span>
                  <strong>
                    {data.points.filter(flagged).length} <small>/ {data.points.length}</small>
                  </strong>
                </div>
                <div>
                  <span>Training rows</span>
                  <strong>{data.training_count}</strong>
                </div>
              </div>
              <p className="anomaly-caption">
                Baseline from {localDate(data.train_start)} to {localDate(data.train_end)}.
              </p>
              <div className="anomaly-foot">
                <span>
                  <Cpu size={15} />
                  {data.features.map((f) => signals[f].short).join(' · ')}
                </span>
              </div>
            </>
          ) : (
            <>
              <div className="anomaly-row anomaly-capacity">
                <strong>
                  {data.status === 'waiting' ? 'Waiting for variation' : 'Learning your baseline'}
                </strong>
                <span>
                  {data.training_count} / {data.minimum} minimum
                </span>
              </div>
              <progress
                aria-label="Baseline readings"
                max={data.minimum}
                value={Math.min(data.training_count, data.minimum)}
              />
              <p className="anomaly-caption">
                {data.reason} Scoring starts after {data.minimum} complete samples, usually about five
                minutes.
              </p>
              <Button variant="outline" size="sm" onClick={compare}>
                View evaluation
                <ArrowRight />
              </Button>
            </>
          )}
        </section>
        <Disk data={data} />
      </div>
      {latest && data.threshold !== null && (
        <Explorer
          rows={data.points.map((point) => ({ point }))}
          threshold={data.threshold}
          replay={false}
          features={data.features}
        />
      )}
      <p className="anomaly-caption">
        CloudPulse checks for new local readings every five seconds. Only the alert rules in Incidents
        can open an incident.
      </p>
    </>
  )
}

function Report({ view, compare }: { view: View; compare: () => void }) {
  const [data, setData] = useState<Evaluation | LocalReport>()
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    const controller = new AbortController()
    let timer: number
    async function load() {
      let again = view === 'local'
      try {
        const response = await fetch('/api/v1/anomalies/' + view, {
          signal: AbortSignal.any([controller.signal, AbortSignal.timeout(15000)]),
        })
        if (!response.ok) throw new Error()
        const result = (view === 'local' ? localReport : evaluation).parse(await response.json())
        if (!controller.signal.aborted) {
          setData(result)
          setFailed(false)
        }
      } catch {
        if (!controller.signal.aborted) {
          setFailed(true)
          again = true
        }
      }
      if (again && !controller.signal.aborted) timer = window.setTimeout(load, 5000)
    }
    void load()
    return () => {
      controller.abort()
      window.clearTimeout(timer)
    }
  }, [view])
  if (failed)
    return (
      <p role="alert" className="panel anomaly-notice">
        <TriangleAlert size={16} />
        Analysis unavailable. Check that the local API is running. Retrying automatically.
      </p>
    )
  if (!data)
    return (
      <p role="status" className="panel anomaly-notice">
        Loading {view === 'local' ? 'local readings' : 'synthetic evaluation'}…
      </p>
    )
  return 'model' in data ? <Comparison data={data} /> : <Live data={data} compare={compare} />
}

export default function Analysis({ local }: { local: boolean }) {
  const [view, setView] = useState<View>(local ? 'local' : 'evaluation')
  const [guide, setGuide] = useState(false)
  return (
    <div className="anomaly">
      <div className="anomaly-row">
        {local ? (
          <div className="anomaly-switch" role="group" aria-label="Analysis source">
            <button aria-pressed={view === 'local'} onClick={() => setView('local')}>
              <Laptop size={15} />
              Local model
            </button>
            <button aria-pressed={view === 'evaluation'} onClick={() => setView('evaluation')}>
              <ChartNoAxesColumn size={15} />
              Evaluation
            </button>
          </div>
        ) : (
          <span className="anomaly-caption">
            Fixed synthetic replay, separate from the simulated fleet.
          </span>
        )}
        <Button variant="ghost" size="sm" onClick={() => setGuide(true)}>
          <BookOpen />
          Reading guide
        </Button>
      </div>
      <Report key={view} view={view} compare={() => setView('evaluation')} />
      {guide && <ReadingGuide close={() => setGuide(false)} />}
    </div>
  )
}
