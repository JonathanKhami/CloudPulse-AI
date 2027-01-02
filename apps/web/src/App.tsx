import { AssistantPanel } from '@/features/assistant/Panel'
import { AnomalyPanel } from '@/features/anomalies/Panel'
import { lazy, Suspense, useEffect, useMemo, useState } from 'react'
import { Layers, Pause, Play, RefreshCw } from 'lucide-react'
import { Shell } from './components/Shell'
import {
  currentPage,
  demoMode,
  localAllowed,
  pages,
  type DashboardProps,
  type Source,
  type Page,
} from './components/navigation'
import { Search } from './components/Search'
import { Hint, Choice } from './components/Controls'
import { Button } from './components/ui/button'
import { Summary } from './features/overview/Summary'
import { TimeRange } from './features/overview/TimeRange'
import { Details, IncidentList, type Selection } from './features/incidents/Events'
import { Servers } from './features/infrastructure/Servers'
import { environments, inventory, type Environment, type Incident, type WindowKey } from './data/fleet'
import { historyFor, serversAt } from './data/telemetry'
import { cn } from './lib/utils'

import { Charts } from './features/overview/Charts'

const FailureSimulator = lazy(() =>
  import('./features/operations/Operations').then((module) => ({ default: module.FailureSimulator })),
)
const LocalDashboard = lazy(() => import('./features/local/LocalDashboard'))

const speeds = { '2 seconds': 2000, '5 seconds': 5000, '10 seconds': 10000, '30 seconds': 30000 }
type Speed = keyof typeof speeds
type FilterPreset = 'healthy' | 'alerts' | 'uptime' | undefined

function App() {
  const [source, setSource] = useState<Source>(() =>
    !demoMode && localAllowed && sessionStorage.getItem('source') !== 'simulated'
      ? 'local'
      : 'simulated',
  )
  const [route, setRoute] = useState<{ page: Page; preset?: FilterPreset }>(() => ({
    page: currentPage(),
  }))
  const page =
    demoMode && route.page === 'devices'
      ? 'simulator'
      : route.page === 'processes' && source === 'simulated'
        ? 'overview'
        : route.page
  function go(next: Page, preset?: FilterPreset) {
    if (page !== next) history.pushState(null, '', '#' + next)
    setRoute({ page: next, preset })
    window.scrollTo(0, 0)
  }
  function changeSource(next: Source) {
    if (source === next) return
    sessionStorage.setItem('source', next)
    setSource(next)
    go('overview')
  }
  useEffect(() => {
    function back() {
      setRoute({ page: currentPage() })
      window.scrollTo(0, 0)
    }
    window.addEventListener('popstate', back)
    return () => window.removeEventListener('popstate', back)
  }, [])
  useEffect(() => {
    document.title = pages[page].name + ' · CloudPulse AI'
  }, [page])
  const common = { page, go, changeSource }
  return source === 'local' ? (
    <Suspense
      fallback={
        <p role="status" className="p-6 text-muted-foreground">
          Connecting to your computer…
        </p>
      }
    >
      <LocalDashboard {...common} />
    </Suspense>
  ) : (
    <DemoDashboard {...common} preset={route.preset} />
  )
}

function DemoDashboard({
  page,
  go: visit,
  changeSource,
  preset,
}: DashboardProps & { preset?: FilterPreset }) {
  const [env, setEnv] = useState<Environment>('All environments')
  const [range, setRange] = useState<WindowKey>('1h')
  const [start] = useState(Date.now)
  const [now, setNow] = useState(start)
  const [live, setLive] = useState(true)
  const [speed, setSpeed] = useState<Speed>('5 seconds')
  const [refreshing, setRefreshing] = useState(false)
  const [search, setSearch] = useState(false)
  const [selection, setSelection] = useState<Selection | null>(null)

  const data = useMemo(() => historyFor(env, range, now), [env, range, now])
  const servers = useMemo(() => serversAt(now), [now])
  const scope = inventory(env)
  const visible = scope.hosts.map((host) => servers[host.id])
  const elapsed = Math.floor((now - start) / 60000)
  const { name } = pages[page]
  const chartPage = page === 'overview' || page === 'metrics'

  useEffect(() => {
    if (!live) return
    const id = window.setInterval(() => setNow(Date.now()), speeds[speed])
    return () => window.clearInterval(id)
  }, [live, speed])
  useEffect(() => {
    if (!refreshing) return
    const id = window.setTimeout(() => setRefreshing(false), 520)
    return () => window.clearTimeout(id)
  }, [refreshing])
  function go(next: Page, filter?: FilterPreset) {
    setSelection(null)
    setSearch(false)
    visit(next, filter)
  }
  function openEvent(event: Incident) {
    setSelection({ kind: 'incident', event })
  }
  function openServer(id: number) {
    setSelection({ kind: 'server', id })
  }
  function toggleLive() {
    if (!live) setNow(Date.now())
    setLive(!live)
  }
  const infraProps = { servers: visible, onSelect: openServer, onViewAll: () => go('infrastructure') }
  const eventProps = {
    events: scope.events,
    elapsed,
    onSelect: openEvent,
    onViewAll: () => go('incidents'),
  }
  const pauseLabel = live ? 'Pause updates' : 'Resume updates'

  return (
    <Shell
      source="simulated"
      changeSource={changeSource}
      active={scope.active}
      go={go}
      page={page}
      elapsed={elapsed}
      openIncident={openEvent}
      onSearch={() => setSearch(true)}
      dialogs={
        <>
          {search && (
            <Search
              onClose={() => setSearch(false)}
              go={go}
              select={(target) => {
                setSearch(false)
                setSelection(target)
              }}
            />
          )}
          {selection && (
            <Details
              selected={selection}
              servers={servers}
              start={start}
              onClose={() => setSelection(null)}
              openEvent={openEvent}
              openServer={openServer}
            />
          )}
        </>
      }
    >
      <div className="page-heading">
        <div className="flex items-center gap-3">
          <h1>{name}</h1>
          {page === 'simulator' && <span className="lab-tag">Sandbox</span>}
          {page !== 'settings' &&
            page !== 'simulator' &&
            page !== 'anomalies' &&
            page !== 'assistant' && (
              <Hint
                text={live ? 'Pause updates · Every ' + speed : 'Resume automatic updates'}
                side="bottom"
              >
                <button
                  className={cn('live', !live && 'paused')}
                  onClick={toggleLive}
                  aria-label={pauseLabel}
                >
                  {live ? <i className="dot" /> : <Play size={12} />} {live ? 'Live' : 'Paused'}
                </button>
              </Hint>
            )}
        </div>
        {page !== 'settings' && page !== 'simulator' && page !== 'anomalies' && page !== 'assistant' && (
          <div className="filters">
            <Choice<Environment>
              name="Environment"
              value={env}
              choices={environments}
              onChange={setEnv}
              icon={Layers}
            />
            {chartPage && <TimeRange range={range} onRange={setRange} />}
            <Hint text={'Refresh metrics · Updated ' + new Date(now).toLocaleTimeString()} side="bottom">
              <Button
                variant="outline"
                size="icon"
                className="control refresh"
                aria-label="Refresh metrics"
                onClick={() => {
                  setNow(Date.now())
                  setRefreshing(true)
                }}
              >
                <RefreshCw className={cn(refreshing && 'spin-once')} />
              </Button>
            </Hint>
          </div>
        )}
      </div>
      {page === 'assistant' && <AssistantPanel local={false} />}
      {page === 'anomalies' && <AnomalyPanel local={false} />}
      {page === 'simulator' && (
        <Suspense fallback={<p role="status">Loading simulator…</p>}>
          <FailureSimulator />
        </Suspense>
      )}
      {page === 'overview' && (
        <Summary
          servers={visible}
          active={scope.active.length}
          onSelect={(kind) => {
            if (kind === 'uptime') go('infrastructure', 'uptime')
            else if (kind === 'alerts') go('incidents', 'alerts')
            else go('infrastructure', kind === 'healthy' ? 'healthy' : undefined)
          }}
        />
      )}
      {page === 'metrics' && (
        <p className="section-note">
          Simulated readings across {visible.length} servers.
          {demoMode
            ? ' The demo runs without sampling your computer.'
            : ' Select Local host when running locally to view recorded measurements.'}
        </p>
      )}
      {chartPage && <Charts data={data} range={range} onRange={setRange} />}
      {page === 'overview' && (
        <div className="bottom-grid">
          <Servers compact {...infraProps} />
          <IncidentList compact {...eventProps} />
        </div>
      )}
      {page === 'infrastructure' && (
        <>
          <p className="section-note">
            Select a simulated server to inspect its current readings, 30-day uptime and related
            incidents.
          </p>
          <Servers
            key={preset}
            initialStatus={preset === 'healthy' ? 'Healthy' : undefined}
            byUptime={preset === 'uptime'}
            {...infraProps}
          />
        </>
      )}
      {page === 'incidents' && (
        <>
          <p className="section-note">
            This demo history is read-only. Open Failure Simulator to trigger and manage a sandbox
            incident.
          </p>
          <IncidentList
            key={preset}
            initial={preset === 'alerts' ? 'Active' : 'All incidents'}
            {...eventProps}
          />
        </>
      )}
      {page === 'settings' && (
        <section className="panel max-w-3xl space-y-6 p-6">
          <div>
            <h2>Demo preferences</h2>
            <p className="section-note mt-2">These settings apply until you reload the dashboard.</p>
            {demoMode && (
              <p className="section-note mt-2">
                This demo uses simulated data. Stopping the demo server clears its sandbox history.
              </p>
            )}
          </div>
          <div className="preference">
            Automatic updates
            <Button variant="outline" onClick={toggleLive}>
              {live ? <Pause /> : <Play />}
              {pauseLabel}
            </Button>
          </div>
          <div className="preference">
            Refresh interval
            <Choice<Speed>
              name="Refresh interval"
              value={speed}
              choices={Object.keys(speeds) as Speed[]}
              onChange={setSpeed}
            />
          </div>
          <div className="preference">
            Environment
            <Choice<Environment>
              name="Environment"
              value={env}
              choices={environments}
              onChange={setEnv}
            />
          </div>
          <div className="preference">
            Chart time range
            <TimeRange range={range} onRange={setRange} />
          </div>
          <Button
            variant="secondary"
            onClick={() => {
              setSpeed('5 seconds')
              setEnv('All environments')
              setRange('1h')
              setNow(Date.now())
              setLive(true)
            }}
          >
            Restore defaults
          </Button>
        </section>
      )}
    </Shell>
  )
}
export default App
