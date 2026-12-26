import { useEffect, useState } from 'react'
import { ChevronRight, Download, FileSearch, Mail, X } from 'lucide-react'
import { Modal } from '@/components/Controls'
import { Button } from '@/components/ui/button'
import { filterLogs, services, stamp, inboxSchema, type Report, type Letter, type Source } from './model'

export function Logs({
  data,
  id,
  clear,
  inspect,
}: {
  data: Report
  id: string
  clear: () => void
  inspect: (id: string) => void
}) {
  const empty = { level: '', service: '', query: '', minutes: 0 }
  const [filters, set] = useState(empty)
  const [limit, more] = useState(25)
  const [now, time] = useState(Date.now)
  useEffect(() => {
    const timer = setInterval(() => time(Date.now()), 5000)
    return () => clearInterval(timer)
  }, [])
  const rows = filterLogs(data.logs, { ...filters, incident: id }, now)
  return (
    <>
      <div className="ops-tools">
        <h2>Log explorer</h2>
        <input
          type="search"
          aria-label="Search logs"
          placeholder="Search logs…"
          value={filters.query}
          onChange={(e) => set({ ...filters, query: e.target.value })}
        />
        <select
          aria-label="Log service"
          value={filters.service}
          onChange={(e) => set({ ...filters, service: e.target.value })}
        >
          <option value="">All services</option>
          {(data.source === 'local' ? ['local'] : services).map((service) => (
            <option key={service}>{service}</option>
          ))}
        </select>
        <select
          aria-label="Log level"
          value={filters.level}
          onChange={(e) => set({ ...filters, level: e.target.value })}
        >
          <option value="">All levels</option>
          <option value="info">Info</option>
          <option value="warning">Warning</option>
          <option value="error">Error</option>
        </select>
        <select
          aria-label="Log time"
          value={filters.minutes}
          onChange={(e) => set({ ...filters, minutes: Number(e.target.value) })}
        >
          <option value={0}>All time</option>
          <option value={5}>Last 5 minutes</option>
          <option value={60}>Last hour</option>
          <option value={1440}>Last day</option>
        </select>
        {id && (
          <Button variant="secondary" size="sm" onClick={clear} aria-label="Clear incident filter">
            {id}
            <X />
          </Button>
        )}
      </div>
      {!rows.length && (
        <div className="ops-empty">
          <FileSearch size={24} />
          <h2>{data.logs.length ? 'No matching events' : 'No events recorded yet'}</h2>
          {data.logs.length > 0 && (
            <Button
              size="sm"
              variant="outline"
              onClick={() => {
                clear()
                set(empty)
              }}
            >
              Clear filters
            </Button>
          )}
        </div>
      )}
      {rows.slice(0, limit).map((row, i) => (
        <div className="ops-row log-row" key={row.time + '-' + i}>
          <time dateTime={row.time}>{stamp(row.time)}</time>
          <span className={'ops-level ' + row.level}>{row.level}</span>
          <span>{row.service}</span>
          <span>
            {row.message}
            {row.incident_id && data.incidents.some((item) => item.id === row.incident_id) && (
              <button
                className="ml-2 text-blue-400 hover:underline"
                onClick={() => inspect(row.incident_id!)}
              >
                {row.incident_id}
              </button>
            )}
          </span>
        </div>
      ))}
      {limit < rows.length && (
        <Button className="m-3" size="sm" variant="ghost" onClick={() => more(limit + 25)}>
          Show more
        </Button>
      )}
    </>
  )
}

export function Inbox({ source }: { source: Source }) {
  const [items, setItems] = useState<Letter[]>()
  const [error, fail] = useState(false)
  const [selected, open] = useState<Letter>()
  const url = '/api/v1/notifications/' + source
  useEffect(() => {
    const stop = new AbortController()
    let timer: number
    async function fetchMail() {
      try {
        const response = await fetch(url, {
          signal: AbortSignal.any([stop.signal, AbortSignal.timeout(6000)]),
          cache: 'no-store',
        })
        if (!response.ok) throw new Error()
        const data = inboxSchema.parse(await response.json())
        if (!stop.signal.aborted) {
          setItems(data)
          fail(false)
        }
      } catch {
        if (!stop.signal.aborted) fail(true)
      }
      if (!stop.signal.aborted) timer = window.setTimeout(fetchMail, 3500)
    }
    void fetchMail()
    return () => {
      stop.abort()
      clearTimeout(timer)
    }
  }, [url])
  return (
    <>
      <div className="ops-tools">
        <h2>Email previews</h2>
        <span className="text-muted-foreground">Saved locally when an incident opens or resolves.</span>
      </div>
      {error && (
        <p role="alert" className="p-4 text-amber-300">
          Could not refresh email previews. Retrying…
        </p>
      )}
      {!error && !items?.length && (
        <div className="ops-empty">
          <Mail size={25} />
          {items ? 'No email previews yet' : 'Checking for messages…'}
        </div>
      )}
      {items?.map((item) => (
        <button className="ops-row mail-row" key={item.id} onClick={() => open(item)}>
          <Mail size={16} className="text-blue-400" />
          <span>{item.subject}</span>
          <time dateTime={item.time}>{stamp(item.time)}</time>
          <ChevronRight size={15} />
        </button>
      ))}
      {selected && (
        <Modal
          title={selected.subject}
          description={'To ' + selected.recipient + ' · ' + stamp(selected.time)}
          onClose={() => open(undefined)}
        >
          <div className="max-h-80 overflow-auto rounded-lg border bg-background p-4 text-sm leading-6 whitespace-pre-wrap">
            {selected.body}
          </div>
          <a
            className="flex items-center gap-2 text-blue-400 hover:underline"
            href={url + '/' + encodeURIComponent(selected.id)}
            download
          >
            <Download size={16} />
            Download email (.eml)
          </a>
        </Modal>
      )}
    </>
  )
}
