import { useEffect, useState } from 'react'
import {
  BookOpen,
  ChevronDown,
  FileSearch,
  FlaskConical,
  Laptop,
  RefreshCw,
  ShieldCheck,
  TriangleAlert,
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Modal } from '@/components/Controls'
import { signals } from '@/features/operations/model'
import { catalog, initialCase, scopeLabel, type Catalog, type Scope } from './model'
import { Investigation } from './Investigation'
import './assistant.css'

function Guide({ close }: { close: () => void }) {
  return (
    <Modal title="How the assistant works" description="Read-only incident analysis" onClose={close}>
      <div className="space-y-3 text-[13px] leading-relaxed text-muted-foreground">
        <h2>Start with evidence</h2>
        <p>
          The example is a fixed simulation. Sandbox contains your own simulations. Local host uses your
          computer's saved incidents. Reports are snapshots. Refresh to check for new events.
        </p>
        <p>
          Ask about timing, alert rules, impact, possible causes or follow-up checks. Each numbered
          citation opens a record, verified log or reviewed guide. A possible cause is a lead to
          investigate.
        </p>
        <h2>Optional local AI</h2>
        <p>
          Evidence reports work immediately. For an AI draft, start Ollama on this computer and install
          the model listed under Sources. With the default model, run these commands in separate Terminal
          windows.
        </p>
        <pre className="rounded-lg bg-background p-3 whitespace-pre-wrap">
          ollama serve{'\n'}ollama pull qwen2.5:3b
        </pre>
        <p>
          Choose Draft with local AI to let the model select a summary, a possible cause and a check from
          approved sentences. CloudPulse sends the topic and verified evidence to the local model. Your
          question stays out of the prompt. Avoid entering secrets.
        </p>
        <p>
          If the model is unavailable or returns unapproved content, CloudPulse shows its standard
          evidence report. The assistant cannot run commands or change alerts.
        </p>
      </div>
    </Modal>
  )
}

function CaseBrowser({
  source,
  selected,
  select,
  reload,
}: {
  source: Scope
  selected: string
  select: (id: string) => void
  reload: () => void
}) {
  const [data, setData] = useState<Catalog>()
  const [failed, fail] = useState(false)
  useEffect(() => {
    const controller = new AbortController()
    async function load() {
      try {
        const response = await fetch('/api/v1/assistant/' + source + '/incidents', {
          signal: AbortSignal.any([controller.signal, AbortSignal.timeout(12000)]),
        })
        if (!response.ok) throw new Error()
        const result = catalog.parse(await response.json())
        if (result.source !== source) throw new Error()
        if (!controller.signal.aborted) setData(result)
      } catch {
        if (!controller.signal.aborted) fail(true)
      }
    }
    void load()
    return () => controller.abort()
  }, [source])

  if (failed)
    return (
      <div role="alert" className="connection-note">
        <TriangleAlert size={17} />
        Incident history is unavailable. Check the local API.
        <Button variant="outline" size="sm" onClick={reload}>
          Retry
        </Button>
      </div>
    )
  if (!data)
    return (
      <p role="status" className="panel p-6 text-muted-foreground">
        Loading incident history…
      </p>
    )
  const item = selected ? data.incidents.find((i) => i.id === selected) : data.incidents[0]
  return (
    <>
      {data.incidents.length > 0 && source !== 'example' && (
        <label className="as-case">
          Incident
          <span>
            <select value={item?.id ?? ''} onChange={(e) => select(e.target.value)}>
              {!item && (
                <option value="" disabled>
                  Choose an incident
                </option>
              )}
              {data.incidents.map((i) => (
                <option key={i.id} value={i.id}>
                  {i.id} · {signals[i.metric].label} · {i.service}
                </option>
              ))}
            </select>
            <ChevronDown size={16} />
          </span>
        </label>
      )}
      {item ? (
        <Investigation key={item.id} catalog={data} id={item.id} refresh={reload} />
      ) : (
        <section className="panel as-empty">
          <FileSearch size={32} className="text-blue-400" />
          <h2>
            {selected
              ? 'Incident unavailable'
              : source === 'sandbox'
                ? 'No sandbox incidents yet'
                : 'No local incidents yet'}
          </h2>
          <p>
            {selected
              ? 'This incident is missing from the selected source.'
              : source === 'sandbox'
                ? 'Start a timed outage in Failure Simulator, then return here to inspect its logs.'
                : 'CloudPulse needs a saved alert to build a local report. You can try the example now.'}
          </p>
          <Button variant="outline" asChild>
            <a href={source === 'sandbox' ? '#simulator' : '#incidents'}>
              {source === 'sandbox' ? 'Open Failure Simulator' : 'Open Incidents'}
            </a>
          </Button>
        </section>
      )}
    </>
  )
}

export default function Assistant({ local }: { local: boolean }) {
  const [target, setTarget] = useState(() => initialCase(location.hash, local))
  const [guide, showGuide] = useState(false)
  const [version, refresh] = useState(0)
  const sources: Scope[] = local ? ['example', 'sandbox', 'local'] : ['example', 'sandbox']
  function choose(source: Scope, id = '') {
    setTarget({ source, id })
    const params = new URLSearchParams({ source })
    if (id) params.set('incident', id)
    history.replaceState(null, '', '#assistant?' + params)
  }
  const icons = { example: FileSearch, sandbox: FlaskConical, local: Laptop }
  return (
    <div className="assistant">
      <div className="as-row">
        <div role="group" aria-label="Incident source" className="as-tabs">
          {sources.map((source) => {
            const Icon = icons[source]
            return (
              <button
                key={source}
                aria-pressed={target.source === source}
                onClick={() => choose(source)}
              >
                <Icon size={15} />
                {scopeLabel[source]}
              </button>
            )
          })}
        </div>
        <div className="as-actions">
          <span className="as-readonly">
            <ShieldCheck size={15} />
            Read only
          </span>
          <Button size="sm" variant="ghost" onClick={() => showGuide(true)}>
            <BookOpen />
            How it works
          </Button>
          <Button
            size="icon-sm"
            variant="outline"
            aria-label="Refresh incident history"
            onClick={() => refresh((x) => x + 1)}
          >
            <RefreshCw />
          </Button>
        </div>
      </div>
      <CaseBrowser
        key={target.source + version}
        source={target.source}
        selected={target.id}
        select={(id) => choose(target.source, id)}
        reload={() => refresh((x) => x + 1)}
      />
      {guide && <Guide close={() => showGuide(false)} />}
    </div>
  )
}
