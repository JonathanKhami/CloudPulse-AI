import { AssistantPanel } from '@/features/assistant/Panel'
import { AnomalyPanel } from '@/features/anomalies/Panel'
import { Operations, FailureSimulator } from '@/features/operations/Operations'
import { useReport } from '@/features/operations/useReport'
import { signals } from '@/features/operations/model'
import { useState } from 'react'
import { FlaskConical, Laptop, Pause, Play, RefreshCw, ShieldCheck, TriangleAlert } from 'lucide-react'
import { Shell } from '@/components/Shell'
import { Hint } from '@/components/Controls'
import { Search } from '@/components/Search'
import { pages, type DashboardProps, type Page } from '@/components/navigation'
import { Button } from '@/components/ui/button'
import { type WindowKey } from '@/data/fleet'
import { useLocalFeed } from '@/hooks/useLocalFeed'
import { Charts } from '@/features/overview/Charts'
import { TimeRange } from '@/features/overview/TimeRange'
import { cn } from '@/lib/utils'
import { ProcessTable, TaskDetails, type SelectedTask } from './Processes'
import { HostSummary, HostPanel } from './Host'

export default function LocalDashboard({ page, go: visit, changeSource }: DashboardProps) {
  const [range, setRange] = useState<WindowKey>('1h')
  const [search, setSearch] = useState(false)
  const [selected, select] = useState<SelectedTask | null>(null)
  const feed = useLocalFeed(range)
  const incidents = useReport('local')
  const alerts = incidents.report?.incidents
    .filter((i) => i.status !== 'resolved')
    .map((item) => ({
      id: item.id,
      title: signals[item.metric].label,
      critical: item.severity === 'critical',
    }))
  const chartPage = page === 'overview' || page === 'metrics'
  const recorded = feed.samples.at(-1)
  const platform = feed.metadata?.platform ?? 'Local host'
  const storage = feed.metadata
    ? feed.metadata.backend === 'postgresql'
      ? 'PostgreSQL'
      : 'SQLite'
    : 'Unavailable'
  const stale = feed.status === 'Stale'
  const tasks = stale ? undefined : feed.tasks
  const label = feed.paused ? 'Resume updates' : 'Pause updates'
  function go(next: Page) {
    setSearch(false)
    select(null)
    visit(next)
  }
  function useDemo() {
    changeSource('simulated')
  }
  const canMonitor = chartPage || page === 'processes' || page === 'infrastructure'

  return (
    <Shell
      source="local"
      changeSource={changeSource}
      active={[]}
      alerts={alerts}
      incidentOffline={incidents.offline}
      elapsed={0}
      page={page}
      go={go}
      onSearch={() => setSearch(true)}
      dialogs={
        <>
          {search && (
            <Search
              onClose={() => setSearch(false)}
              go={go}
              tasks={tasks}
              showTask={(item) => {
                select(item)
                setSearch(false)
              }}
            />
          )}
          {selected && <TaskDetails selection={selected} onClose={() => select(null)} />}
        </>
      }
      openIncident={useDemo}
    >
      <div className="page-heading">
        <div className="flex items-center gap-3">
          <h1>{pages[page].name}</h1>
          {page === 'simulator' && <span className="lab-tag">Sandbox</span>}
          {canMonitor && (
            <Hint
              text={
                feed.paused ? 'Resume live updates' : 'Pause this view. Background collection continues.'
              }
              side="bottom"
            >
              <button
                className={cn('live', feed.status !== 'Live' && 'paused')}
                onClick={feed.toggle}
                aria-label={label}
              >
                {feed.paused ? <Play size={12} /> : <i className="dot" />}
                {feed.status}
              </button>
            </Hint>
          )}
        </div>
        {canMonitor && (
          <div className="filters">
            <Hint
              text={page === 'infrastructure' ? 'Back to Overview' : 'View host details'}
              side="bottom"
            >
              <Button
                variant="outline"
                className="control"
                onClick={() => go(page === 'infrastructure' ? 'overview' : 'infrastructure')}
              >
                <Laptop />
                {platform === 'macOS' ? 'This Mac' : platform}
              </Button>
            </Hint>
            {chartPage && <TimeRange range={range} onRange={setRange} />}
            <Hint text="Reload the latest stored readings" side="bottom">
              <Button
                variant="outline"
                size="icon"
                aria-label="Refresh metrics"
                className="control refresh"
                onClick={feed.refresh}
              >
                <RefreshCw className={cn(feed.refreshing && 'animate-spin')} />
              </Button>
            </Hint>
          </div>
        )}
      </div>
      {page === 'overview' && !incidents.offline && !!alerts?.length && (
        <button className="active-local" onClick={() => go('incidents')}>
          <TriangleAlert size={16} /> {alerts.length} active local{' '}
          {alerts.length === 1 ? 'incident' : 'incidents'} · {alerts[0].title}
          <span className="ml-auto text-xs">View history →</span>
        </button>
      )}
      {canMonitor && (feed.failed || stale || feed.status === 'Reconnecting') && (
        <div role="alert" className="connection-note">
          <TriangleAlert size={18} />
          <div>
            {stale
              ? 'Readings are stale.'
              : feed.failed
                ? 'Could not load local history.'
                : 'Live stream interrupted.'}
            {recorded && ' Last sample at ' + new Date(recorded.time).toLocaleString() + '.'}{' '}
            {feed.paused ? 'Resume or reload to try again.' : 'Reconnecting automatically.'}
          </div>
          <Button variant="ghost" size="sm" onClick={feed.refresh}>
            Retry now
          </Button>
        </div>
      )}
      {canMonitor && !recorded && (
        <section className="panel flex flex-col items-center gap-3 px-5 py-16 text-center" role="status">
          <Laptop className="text-blue-400" size={30} />
          <h2>{feed.failed ? 'Local metrics unavailable' : 'Waiting for your first reading'}</h2>
          <p className="section-note">
            {feed.failed
              ? 'Check that the local API is running.'
              : 'The collector samples the computer running the API every five seconds.'}
          </p>
          <Button variant="outline" onClick={useDemo}>
            <FlaskConical />
            Explore simulated data
          </Button>
        </section>
      )}
      {recorded && (
        <>
          {page === 'overview' && (
            <HostSummary point={recorded} count={tasks?.processes.length} go={go} />
          )}
          {page === 'metrics' && (
            <p className="section-note">
              Recorded on {platform} every five seconds. Latency and errors cover CloudPulse API
              requests. A dash means no reading was available.
            </p>
          )}
          {chartPage && (
            <Charts
              data={feed.samples}
              range={range}
              onRange={setRange}
              mode={page === 'overview' ? 'local' : 'all'}
            />
          )}
          {page === 'overview' && (
            <div className="bottom-grid">
              <ProcessTable tasks={tasks} onSelect={select} viewAll={() => go('processes')} />
              <HostPanel point={recorded} platform={platform} storage={storage} go={go} />
            </div>
          )}
          {page === 'processes' && (
            <>
              <p className="section-note">
                Processes the API account can read. Select a row to inspect a snapshot. Process names and
                IDs stay in memory.
              </p>
              <ProcessTable tasks={tasks} onSelect={select} />
            </>
          )}
          {page === 'infrastructure' && (
            <div className="host-grid">
              <HostPanel point={recorded} platform={platform} storage={storage} expanded go={go} />
              <ProcessTable tasks={tasks} onSelect={select} viewAll={() => go('processes')} />
            </div>
          )}
        </>
      )}
      {page === 'incidents' && <Operations api={incidents} launch={() => go('simulator')} />}
      {page === 'assistant' && <AssistantPanel local={true} />}
      {page === 'anomalies' && <AnomalyPanel local />}
      {page === 'simulator' && <FailureSimulator />}
      {page === 'settings' && (
        <section className="panel max-w-3xl space-y-5 p-6">
          <h2>Local monitoring</h2>
          <p className="section-note">
            The collector measures the machine running FastAPI. It continues to record while the
            dashboard is paused or showing simulated data. Use Ctrl+C in Terminal to stop it.
          </p>
          <div className="preference">
            Dashboard updates
            <Button variant="outline" onClick={feed.toggle}>
              {feed.paused ? <Play /> : <Pause />}
              {label}
            </Button>
          </div>
          <div className="preference">
            Chart time range
            <TimeRange range={range} onRange={setRange} />
          </div>
          <div className="preference">
            History database <strong>{storage}</strong>
          </div>
          <div className="preference">
            Sampling interval <span>5 seconds</span>
          </div>
          <div className="preference">
            History retention <span>7 days</span>
          </div>
          <p className="flex items-start gap-2 rounded-md bg-emerald-400/5 p-3 text-[13px] leading-5 text-emerald-300">
            <ShieldCheck size={18} />
            Read-only process snapshots. Command lines and environment variables are excluded. No process
            information is saved to the history database.
          </p>
          <Button variant="outline" onClick={useDemo}>
            <FlaskConical />
            Switch to simulated data
          </Button>
        </section>
      )}
    </Shell>
  )
}
