import { useAccess } from '@/hooks/useAccess'
import { useState } from 'react'
import {
  FileText,
  FlaskConical,
  History as HistoryIcon,
  Laptop,
  Mail,
  RefreshCw,
  SlidersHorizontal,
  TriangleAlert,
  X,
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import { localAllowed } from '@/components/navigation'
import { useReport, type Controller } from './useReport'
import { Simulator } from './Simulator'
import { History, Rules, Summary, EditRule, Detail } from './Records'
import { Logs, Inbox } from './Explorer'
import type { Rule } from './model'
import './operations.css'

const tabs = [
  ['History', HistoryIcon],
  ['Alert rules', SlidersHorizontal],
  ['Logs', FileText],
  ['Email', Mail],
] as const
type Tab = (typeof tabs)[number][0]

function Sandbox() {
  const api = useReport('sandbox')
  return <Operations api={api} sandbox />
}

export function FailureSimulator() {
  return localAllowed ? (
    <Sandbox />
  ) : (
    <section className="panel flex flex-col items-center gap-3 p-10 text-center">
      <FlaskConical className="text-blue-400" />
      <h2>Run the simulator locally</h2>
      <p className="section-note">
        Start CloudPulse on your computer with <code>python3 scripts/dev.py</code> and open the local
        dashboard. Shared previews show the example fleet only.
      </p>
    </section>
  )
}

export function Operations({
  api,
  sandbox = false,
  launch,
}: {
  api: Controller
  sandbox?: boolean
  launch?: () => void
}) {
  const { admin } = useAccess()
  const [tab, select] = useState<Tab>('History')
  const [detail, inspect] = useState('')
  const [logId, filter] = useState('')
  const [rule, edit] = useState<Rule>()
  const data = api.report
  const item = data?.incidents.find((i) => i.id === detail)
  function close() {
    inspect('')
    edit(undefined)
    api.dismiss()
  }
  function change(to: Tab) {
    filter('')
    select(to)
  }
  const disconnected = api.offline
  return (
    <>
      {disconnected && (
        <div className="connection-note" role="alert">
          <TriangleAlert size={18} />
          <p>
            Incident service unavailable. {data ? 'Showing the last saved view. ' : ''}Check the local
            API. Retrying automatically.
          </p>
          <Button variant="ghost" size="sm" onClick={api.refresh}>
            Retry now
          </Button>
        </div>
      )}
      {!data && !disconnected && (
        <div className="panel p-8 text-sm text-muted-foreground" role="status">
          Loading {sandbox ? 'sandbox' : 'local'} history…
        </div>
      )}
      {api.error && !rule && !item && (
        <div className="connection-note" role="alert">
          <TriangleAlert size={17} />
          {api.error}
          <Button onClick={api.dismiss} size="icon-sm" variant="ghost" aria-label="Dismiss error">
            <X />
          </Button>
        </div>
      )}
      {data && (
        <>
          {!admin ? (
            <p className="section-note">
              Viewer access · Only admins can change rules, acknowledge incidents or run simulations.
            </p>
          ) : sandbox ? (
            <Simulator data={data} api={api} inspect={inspect} edit={edit} />
          ) : (
            <div className="flex flex-wrap items-center justify-between gap-3">
              <p className="flex items-center gap-2 text-[13px] text-muted-foreground">
                <Laptop className="text-blue-400" size={17} />
                Local host · Rules run every five seconds
              </p>
              <Button variant="outline" onClick={launch}>
                <FlaskConical />
                Open failure simulator
              </Button>
            </div>
          )}
          <Summary data={data} />
          <section className="panel ops-panel">
            <div className="ops-tabs">
              <div role="group" aria-label={sandbox ? 'Sandbox records' : 'Local records'}>
                {tabs.map(([label, Icon]) => (
                  <button key={label} aria-pressed={tab === label} onClick={() => change(label)}>
                    <Icon size={16} />
                    {label}
                  </button>
                ))}
              </div>
              <Button
                aria-label="Refresh incident data"
                variant="ghost"
                size="icon-sm"
                onClick={api.refresh}
                disabled={api.busy}
              >
                <RefreshCw size={16} />
              </Button>
            </div>
            {tab === 'History' && (
              <History data={data} inspect={inspect} rules={() => change('Alert rules')} />
            )}
            {tab === 'Alert rules' && <Rules data={data} edit={edit} />}
            {tab === 'Logs' && (
              <Logs key={logId} id={logId} clear={() => filter('')} data={data} inspect={inspect} />
            )}
            {tab === 'Email' && <Inbox source={data.source} />}
          </section>
          <p className="text-xs leading-5 text-muted-foreground">
            {sandbox
              ? 'Sandbox timings use simulated sample timestamps.'
              : 'Local timings use captured measurements.'}{' '}
            Averages cover the last 100 incidents kept for this source. Only resolved incidents count
            toward resolution time.
          </p>
          {rule && <EditRule initial={rule} api={api} close={close} />}
          {item && (
            <Detail
              item={item}
              api={api}
              close={close}
              logs={() => {
                filter(item.id)
                select('Logs')
                close()
                requestAnimationFrame(() =>
                  document.querySelector('.ops-panel')?.scrollIntoView({ block: 'nearest' }),
                )
              }}
            />
          )}
        </>
      )}
    </>
  )
}
