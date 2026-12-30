import { useEffect, useState } from 'react'
import {
  CalendarDays,
  ChevronDown,
  Download,
  FileSpreadsheet,
  FlaskConical,
  Layers,
  RotateCcw,
  Upload,
} from 'lucide-react'
import { Modal } from '@/components/Controls'
import { DateRangeDialog } from '@/components/DateRangeDialog'
import { Button } from '@/components/ui/button'
import {
  dateRange,
  exportCsv,
  maxUpload,
  requestReport,
  type Period,
  type Query,
  type Report,
} from './model'
import { Resources } from './Resources'
import { Spend, Summary } from './Spend'
import './costs.css'

function ImportDialog({
  close,
  submit,
  busy,
  problem,
}: {
  close: () => void
  submit: (q: Query) => void
  busy: boolean
  problem: string
}) {
  const [file, pick] = useState<File>()
  const [error, fail] = useState('')
  const [reading, read] = useState(false)
  async function load() {
    if (!file) return
    if (!file.size || file.size > maxUpload) {
      fail('Choose a non-empty CSV up to 1 MiB.')
      return
    }
    read(true)
    try {
      const csv = new TextDecoder('utf-8', { fatal: true }).decode(await file.arrayBuffer())
      submit({ source: 'upload', csv })
    } catch {
      fail('Could not read this file. Choose a UTF-8 CSV.')
    } finally {
      read(false)
    }
  }
  return (
    <Modal
      title="Import billing CSV"
      description="Use a file you’re authorized to review. No AWS keys are needed."
      onClose={close}
    >
      <div className="cost-import">
        <p>
          In AWS Cost Explorer, choose <strong>Daily</strong>, group by <strong>Service</strong>, then
          download the USD cost report. You can also use the template to include CPU and memory readings
          per resource.
        </p>
        <a href="/api/v1/costs/example.csv" download>
          <Download size={14} /> Download sample CSV
        </a>
        <label>
          Billing CSV · UTF-8 · Up to 1 MiB
          <input
            type="file"
            accept=".csv,text/csv"
            disabled={busy || reading}
            onChange={(e) => {
              pick(e.target.files?.[0])
              fail('')
            }}
          />
        </label>
        <p>
          CloudPulse processes the file on this computer. Leaving this page clears the import. Exclude
          credentials and personal details.
        </p>
        {(error || problem) && (
          <p role="alert" className="text-amber-300">
            {error || problem}
          </p>
        )}
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={close}>
            Cancel
          </Button>
          <Button disabled={!file || busy || reading} onClick={load}>
            {busy || reading ? 'Checking…' : 'Analyze CSV'}
          </Button>
        </div>
      </div>
    </Modal>
  )
}

const example: Query = { source: 'example' }
export default function Costs() {
  const [view, setView] = useState<{ query: Query; data: Report }>()
  const [pending, setPending] = useState<Query | null>(example)
  const [period, setPeriod] = useState<Period>('daily')
  const [dialog, setDialog] = useState<'import' | 'dates' | null>(null)
  const [error, fail] = useState('')
  const [downloading, download] = useState(false)
  useEffect(() => {
    if (!pending) return
    const controller = new AbortController()
    const signal = controller.signal
    async function refresh(query: Query) {
      try {
        const data = await requestReport(query, signal)
        if (signal.aborted) return
        setView({ data, query })
        setDialog(null)
      } catch (e) {
        if (!signal.aborted)
          fail(
            e instanceof Error && e.constructor === Error
              ? e.message
              : 'Could not reach the local API. Try again.',
          )
      } finally {
        if (!signal.aborted) setPending(null)
      }
    }
    queueMicrotask(() => {
      if (!signal.aborted) void refresh(pending)
    })
    return () => controller.abort()
  }, [pending])

  function request(query: Query) {
    fail('')
    setPending(query)
  }
  function close() {
    setPending(null)
    setDialog(null)
    fail('')
  }
  async function save() {
    if (!view) return
    fail('')
    download(true)
    try {
      await exportCsv(view.query, period, view.data)
    } catch {
      fail('Could not download the report. Try again.')
    } finally {
      download(false)
    }
  }
  const data = view?.data
  const busy = !!pending || downloading
  const filtered =
    data && (data.start !== data.minimum || data.end !== data.maximum || data.service !== null)
  function reset() {
    if (view) request({ ...view.query, service: undefined, start: undefined, end: undefined })
  }

  return (
    <div className="cost-page">
      <div className="page-heading">
        <div>
          <h1>Cost Optimization</h1>
          <p>Track AWS spending and review resources for potential savings.</p>
        </div>
        <div className="cost-actions">
          <Button
            variant="outline"
            className="control"
            disabled={busy}
            onClick={() => {
              fail('')
              setDialog('import')
            }}
          >
            <Upload /> Import CSV
          </Button>
          <Button disabled={busy || !data?.daily.length} onClick={save}>
            <Download />
            {downloading ? 'Exporting…' : 'Export CSV'}
          </Button>
        </div>
      </div>
      {dialog === 'import' && (
        <ImportDialog problem={error} busy={busy} close={close} submit={request} />
      )}
      {error && dialog !== 'import' && (
        <div role="alert" className="cost-row panel p-4 text-amber-300">
          {error}
          <Button variant="outline" onClick={view ? close : () => request(example)}>
            {view ? 'Dismiss' : 'Retry'}
          </Button>
        </div>
      )}
      {pending && (
        <p className={view ? 'sr-only' : 'panel p-10 text-center text-muted-foreground'} role="status">
          Loading costs…
        </p>
      )}
      {data && view && (
        <>
          {dialog === 'dates' && (
            <DateRangeDialog
              data={{
                start: data.start,
                end: data.end,
                available_start: data.minimum,
                available_end: data.maximum,
              }}
              close={close}
              apply={(dates) => {
                close()
                request({ ...view.query, ...dates })
              }}
            />
          )}
          <div className="cost-row" inert={busy}>
            <div className="cost-actions">
              {data.source === 'example' ? (
                <span className="cost-source">
                  <FlaskConical size={15} />
                  Sample AWS bill
                </span>
              ) : (
                <>
                  <span className="cost-source uploaded">
                    <FileSpreadsheet size={15} />
                    Imported CSV
                  </span>
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => {
                      setView(undefined)
                      setPeriod('daily')
                      request(example)
                    }}
                  >
                    Clear import
                  </Button>
                </>
              )}
            </div>
            <div className="cost-actions">
              {filtered && (
                <Button variant="ghost" size="sm" onClick={reset}>
                  <RotateCcw /> Reset
                </Button>
              )}
              <label className="cost-filter">
                <Layers size={15} />
                <select
                  aria-label="Service"
                  value={data.service ?? ''}
                  onChange={(e) => request({ ...view.query, service: e.target.value || undefined })}
                >
                  <option value="">All services</option>
                  {data.services.map((s) => (
                    <option key={s}>{s}</option>
                  ))}
                </select>
                <ChevronDown size={14} />
              </label>
              <Button
                variant="outline"
                className="control"
                aria-label={'Date range, ' + data.start + ' to ' + data.end}
                onClick={() => setDialog('dates')}
              >
                <CalendarDays className="text-muted-foreground" />
                {dateRange(data.start, data.end)}
                <ChevronDown className="size-3.5 text-muted-foreground" />
              </Button>
            </div>
          </div>
          <div className="cost-body" aria-busy={busy} inert={busy}>
            {!data.daily.length ? (
              <section role="status" className="panel grid justify-items-center gap-3 p-10">
                <h2>No charges in this range</h2>
                <Button variant="outline" onClick={reset}>
                  Reset filters
                </Button>
              </section>
            ) : (
              <>
                <Summary data={data} />
                <Spend
                  key={data.service}
                  data={data}
                  period={period}
                  onPeriod={setPeriod}
                  filter={(service) => request({ ...view.query, service: service || undefined })}
                />
                <Resources
                  key={JSON.stringify([data.source, data.service, data.start, data.end])}
                  data={data}
                />
                {data.notices.length > 0 && (
                  <p className="cost-caption" role="status">
                    {data.notices.join(' ')}
                  </p>
                )}
              </>
            )}
          </div>
        </>
      )}
    </div>
  )
}
