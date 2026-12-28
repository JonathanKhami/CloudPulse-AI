import { useEffect, useState } from 'react'
import {
  ArrowUpRight,
  BookOpen,
  ChevronRight,
  ClipboardList,
  Database,
  Download,
  FileText,
  History,
  Lightbulb,
  LoaderCircle,
  Search,
  Send,
  Sparkles,
  TriangleAlert,
} from 'lucide-react'
import { Modal } from '@/components/Controls'
import { Button } from '@/components/ui/button'
import { signals } from '@/features/operations/model'
import {
  brief,
  download,
  headings,
  modes,
  scopeLabel,
  type Brief,
  type Catalog,
  type Claim,
  type Passage,
} from './model'

function utcStamp(iso: string) {
  return new Date(iso).toISOString().slice(0, 19).replace('T', ' ') + ' UTC'
}

const tags = { incident: 'Incident record', log: 'Event log', guide: 'Runbook' }
const icons = { incident: ClipboardList, log: FileText, guide: BookOpen }
const suggestions = [
  'How long did it last?',
  'What triggered it?',
  'What could cause this?',
  'What should I check?',
]
const focusTitle = {
  overview: 'Incident summary',
  duration: 'Time to detection and closure',
  trigger: 'Alert trigger',
  timeline: 'Incident timeline',
  impact: 'Observed impact',
  causes: 'Possible explanation',
  checks: 'Suggested check',
  restricted: 'Read only',
  unsupported: 'Insufficient evidence',
}

function Findings({ data, catalog }: { data: Brief; catalog: Catalog }) {
  const [active, inspect] = useState<Passage | null>(null)
  const observed = data.findings.filter((c) => c.section === 'impact')
  const timeline = data.findings.filter((c) => c.section === 'timeline')
  const additional = data.findings.filter((c) => c.text !== data.answer?.text)
  const causes = additional.filter((c) => c.section === 'hypothesis')
  const checks = additional.filter((c) => c.section === 'check')
  const sources = data.sources
  function citations(c: Claim) {
    return c.sources.map((key) => {
      const index = sources.findIndex((p) => p.id === key)
      return (
        <button
          key={key}
          className="as-citation"
          aria-label={'View source ' + (index + 1)}
          onClick={() => inspect(sources[index])}
        >
          {index + 1}
        </button>
      )
    })
  }
  const simulation = data.source !== 'local'
  return (
    <>
      {data.notices.map((note) => (
        <div key={note} role="status" className="as-notice">
          <TriangleAlert size={16} />
          {note}
        </div>
      ))}
      {sources.length > 0 && (
        <div className="as-grid">
          <article className="panel as-report">
            <div className="as-lead">
              <div className="as-row">
                <h2>
                  <Sparkles />
                  {focusTitle[data.focus]}
                </h2>
                <span className="as-mode">{modes[data.mode]}</span>
              </div>
              {data.answer && (
                <p aria-live="polite">
                  {data.answer.text}
                  {citations(data.answer)}
                </p>
              )}
              {observed
                .filter(
                  (c) =>
                    c.text !== data.answer?.text &&
                    !(data.focus === 'trigger' && data.incident.metric !== 'availability'),
                )
                .map((c) => (
                  <p className="as-impact" key={c.text}>
                    {c.text}
                    {citations(c)}
                  </p>
                ))}
            </div>
            <section>
              <h2>
                <History />
                {headings.timeline}
              </h2>
              <ol className="as-timeline">
                {timeline.map((c, i) => {
                  const [time, text] = c.text.split(' · ')
                  return (
                    <li key={i}>
                      <span>{time}</span>
                      <p>
                        {text}
                        {citations(c)}
                      </p>
                    </li>
                  )
                })}
              </ol>
            </section>
            {causes.length > 0 && (
              <section className="as-reason">
                <div className="as-row">
                  <h2>
                    <Lightbulb />
                    {headings.hypothesis}
                  </h2>
                  <span>Unconfirmed</span>
                </div>
                {simulation && (
                  <p className="as-hint">
                    This event was simulated. These possibilities and checks apply to a real service.
                  </p>
                )}
                <ul>
                  {causes.map((c) => (
                    <li key={c.text}>
                      {c.text}
                      {citations(c)}
                    </li>
                  ))}
                </ul>
              </section>
            )}
            {checks.length > 0 && (
              <section>
                <h2>
                  <ClipboardList />
                  {headings.check}
                </h2>
                <ol className="as-checks">
                  {checks.map((c) => (
                    <li key={c.text}>
                      {c.text}
                      {citations(c)}
                    </li>
                  ))}
                </ol>
              </section>
            )}
          </article>
          <aside className="panel as-sources">
            <div className="as-row">
              <h2>
                <BookOpen />
                Sources
              </h2>
              <span>{sources.length} verified</span>
            </div>
            <div className="as-links">
              {sources.map((s, index) => {
                const Icon = icons[s.kind]
                return (
                  <button key={s.id} onClick={() => inspect(s)}>
                    <span className="as-key">{index + 1}</span>
                    <span>
                      <small>
                        <Icon size={13} />
                        {tags[s.kind]}
                        {s.time && ' · ' + new Date(s.time).toISOString().slice(11, 19) + ' UTC'}
                      </small>
                      <strong>{s.title}</strong>
                    </span>
                    <ChevronRight size={15} />
                  </button>
                )
              })}
            </div>
            <div className="as-info">
              <span>
                <Database size={14} />
                {catalog.index === 'pgvector' ? 'PostgreSQL · pgvector' : 'SQLite · In-memory search'}
              </span>
              <span>
                <Sparkles size={14} />
                {data.mode === 'local_ai' ? 'Drafted with ' : 'Optional model · '}
                {catalog.model}
              </span>
              <span>Snapshot · {utcStamp(data.generated_at)}</span>
              <Button variant="outline" size="sm" onClick={() => download(data)}>
                <Download />
                Download report
              </Button>
            </div>
          </aside>
        </div>
      )}
      {active && (
        <Modal
          title={active.title}
          description={
            tags[active.kind] +
            ' · ' +
            scopeLabel[data.source] +
            (active.time ? ' · ' + utcStamp(active.time) : '')
          }
          onClose={() => inspect(null)}
        >
          <p className="text-sm leading-relaxed text-slate-200">{active.text}</p>
          <div className="border-t pt-4">
            <h2>Referenced in</h2>
            <ul className="mt-2 space-y-2 text-[13px] leading-relaxed text-muted-foreground">
              {Array.from(
                new Set(
                  [...(data.answer ? [data.answer] : []), ...data.findings]
                    .filter((c) => c.sources.includes(active.id))
                    .map((c) => c.text),
                ),
              ).map((text) => (
                <li key={text}>{text}</li>
              ))}
            </ul>
          </div>
        </Modal>
      )}
    </>
  )
}

type Request = { question: string; ai: boolean }
function Report({
  catalog,
  id,
  query,
  refresh,
  reset,
  updateIncident,
}: {
  catalog: Catalog
  id: string
  query: Request
  refresh: () => void
  reset: () => void
  updateIncident: (item: Brief['incident']) => void
}) {
  const [data, setData] = useState<Brief>()
  const [error, setError] = useState('')
  useEffect(() => {
    const controller = new AbortController()
    async function ask() {
      try {
        const response = await fetch('/api/v1/assistant/' + catalog.source + '/report', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ incident_id: id, question: query.question, use_model: query.ai }),
          signal: AbortSignal.any([controller.signal, AbortSignal.timeout(55000)]),
        })
        if (response.status === 404) {
          if (!controller.signal.aborted)
            setError('This incident is no longer available. Refresh the incident list.')
          return
        }
        if (!response.ok) throw new Error()
        const result = brief.parse(await response.json())
        if (result.incident.id !== id || result.source !== catalog.source) throw new Error()
        if (!controller.signal.aborted) {
          setData(result)
          updateIncident(result.incident)
        }
      } catch {
        if (!controller.signal.aborted)
          setError('Could not verify the report. Check the local API and retry.')
      }
    }
    // A discarded StrictMode mount must never consume the local model slot.
    queueMicrotask(() => {
      if (!controller.signal.aborted) void ask()
    })
    return () => controller.abort()
  }, [catalog.source, id, query, updateIncident])
  if (error)
    return (
      <div role="alert" className="connection-note">
        <TriangleAlert size={17} />
        {error}
        <Button size="sm" variant="outline" onClick={refresh}>
          Refresh
        </Button>
      </div>
    )
  if (!data)
    return (
      <div role="status" className="panel as-wait">
        <LoaderCircle className="animate-spin" size={19} />
        {query.ai ? 'Drafting with the local model…' : 'Checking incident evidence…'}
        {query.ai && (
          <Button variant="outline" size="sm" onClick={reset}>
            Cancel
          </Button>
        )}
      </div>
    )
  return <Findings data={data} catalog={catalog} />
}

export function Investigation({
  catalog,
  id,
  refresh,
}: {
  catalog: Catalog
  id: string
  refresh: () => void
}) {
  const [text, edit] = useState('')
  const [query, setQuery] = useState({ question: '', ai: false, version: 0 })
  const [current, updateIncident] = useState(() => catalog.incidents.find((item) => item.id === id)!)
  const { icon: Icon, label } = signals[current.metric]
  function ask(question: string, ai = false) {
    edit(question)
    setQuery((prev) => ({ question: question.trim(), ai, version: prev.version + 1 }))
  }
  function reset() {
    ask('')
  }
  return (
    <>
      <section className="panel as-composer">
        <div className="as-row">
          <div className="as-case-title">
            <span className={'as-icon ' + current.severity}>
              <Icon size={21} />
            </span>
            <div>
              <div>
                <h2>{label}</h2>
                <span className={'as-state ' + current.status}>{current.status}</span>
              </div>
              <p>
                {current.id} · {current.service} ·{' '}
                {new Date(current.detected_at).toLocaleDateString([], {
                  timeZone: 'UTC',
                  month: 'short',
                  day: 'numeric',
                  year: 'numeric',
                })}{' '}
                {catalog.source !== 'local' && ' · Simulation'}
              </p>
            </div>
          </div>
          <Button variant="outline" className="as-draft" onClick={() => ask(text, true)}>
            <Sparkles />
            Draft with local AI
          </Button>
        </div>
        <form
          onSubmit={(e) => {
            e.preventDefault()
            ask(text)
          }}
        >
          <Search size={18} />
          <input
            aria-label="Ask about this incident"
            autoComplete="off"
            maxLength={320}
            value={text}
            onChange={(e) => edit(e.target.value)}
            placeholder="Ask about this incident…"
          />
          <Button size="sm" type="submit" disabled={!text.trim()}>
            <Send />
            Ask
          </Button>
        </form>
        <div className="as-prompts">
          {suggestions.map((s) => (
            <button key={s} aria-pressed={s === query.question} onClick={() => ask(s)}>
              {s}
            </button>
          ))}
          {(query.question || query.ai) && (
            <button className="as-reset" onClick={reset}>
              Full report
              <ArrowUpRight size={13} />
            </button>
          )}
        </div>
      </section>
      <Report
        key={query.version}
        catalog={catalog}
        id={id}
        query={query}
        refresh={refresh}
        updateIncident={updateIncident}
        reset={reset}
      />
    </>
  )
}
