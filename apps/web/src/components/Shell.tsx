import { useAccess } from '@/hooks/useAccess'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import {
  ArrowUpRight,
  LogOut,
  Bell,
  BookOpen,
  ChevronDown,
  FlaskConical,
  Menu,
  Laptop,
  PanelLeft,
  RefreshCw,
  SearchIcon,
  Settings,
  CircleHelp,
  X,
} from 'lucide-react'
import { Dialog, DialogContent, DialogTitle, DialogDescription } from './ui/dialog'
import { Button } from './ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuTrigger,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
} from './ui/dropdown-menu'
import { Hint, Modal } from './Controls'
import { groups, pages, localAllowed, demoMode, type Source, type Page } from './navigation'
import { cn } from '@/lib/utils'
import { age, type Incident } from '@/data/fleet'
import { ReportingPage } from '@/features/ReportingPage'
import { useHealth } from '@/hooks/useHealth'

interface NavProps {
  source: Source
  active: Incident[]
  alerts?: { id: string; title: string; critical: boolean }[]
  incidentOffline?: boolean
  page: Page
  go: (page: Page) => void
  onHelp: () => void
}

function Sidebar({
  source,
  active,
  alerts,
  collapsed,
  go,
  page,
  onHelp,
  health,
  checkHealth,
  mobile = false,
}: NavProps & ReturnType<typeof useHealth> & { collapsed: boolean; mobile?: boolean }) {
  function link(id: Page) {
    if (id === 'processes' && source !== 'local') return null
    if (id === 'devices' && demoMode) return null
    const { icon: Icon, name } = pages[id]
    const count = alerts?.length ?? active.length
    const item = (
      <a
        href={'#' + id}
        aria-current={page === id ? 'page' : undefined}
        aria-label={name}
        onClick={(e) => {
          if (!e.ctrlKey && !e.metaKey && !e.shiftKey) {
            e.preventDefault()
            go(id)
          }
        }}
        className="nav-item"
      >
        <Icon size={18} />
        {!collapsed && name}
        {!collapsed && id === 'incidents' && count > 0 && (
          <span className="incident-badge">{count}</span>
        )}
      </a>
    )
    return collapsed ? (
      <Hint key={id} side="right" text={name}>
        {item}
      </Hint>
    ) : (
      <div key={id}>{item}</div>
    )
  }
  const status = (
    <button
      className="api-status hover:bg-accent focus-visible:-outline-offset-2"
      aria-label={health + ', check connection'}
      aria-live="polite"
      aria-atomic="true"
      aria-disabled={health === 'Checking API'}
      onClick={() => {
        if (health !== 'Checking API') checkHealth()
      }}
    >
      <i
        className={cn(
          'dot',
          health === 'API connected'
            ? 'bg-emerald-400'
            : health === 'API offline'
              ? 'bg-amber-400'
              : 'bg-slate-400',
        )}
      />
      <span className={collapsed ? 'sr-only' : undefined}>{health}</span>
      {!collapsed && health === 'API offline' && <RefreshCw size={14} />}
      {!collapsed && <small>v0.8.0</small>}
    </button>
  )
  return (
    <aside className={cn('sidebar', mobile ? 'mobile-nav' : 'desktop-nav', collapsed && 'narrow')}>
      <a
        href="#overview"
        aria-label="CloudPulse AI home"
        className="brand"
        onClick={(e) => {
          e.preventDefault()
          go('overview')
        }}
      >
        <img src="/pulse.svg" width="36" height="34" alt="" />
        {!collapsed && (
          <span>
            CloudPulse <b>AI</b>
          </span>
        )}
      </a>
      <nav aria-label="Main navigation">
        {groups.map(({ title, items }) => (
          <div key={title} className="nav-group">
            {!collapsed && <div className="nav-label">{title}</div>}
            {items.map(link)}
          </div>
        ))}
        <div className="nav-ending">
          {link('settings')}
          <Hint text="Dashboard guide" side="right">
            <button className="nav-item" aria-label="Documentation" onClick={onHelp}>
              <BookOpen size={18} />
              {!collapsed && (
                <>
                  Documentation
                  <ArrowUpRight className="ml-auto size-3.5" />
                </>
              )}
            </button>
          </Hint>
        </div>
      </nav>
      <Hint
        side="right"
        text={
          health === 'API offline'
            ? 'Check the API again. Simulated readings remain available.'
            : 'Check the API connection · GET /health'
        }
      >
        {status}
      </Hint>
    </aside>
  )
}

export function Shell({
  source,
  changeSource,
  active,
  alerts,
  incidentOffline,
  page,
  go,
  children,
  dialogs,
  elapsed,
  openIncident,
  onSearch,
}: Omit<NavProps, 'onHelp'> & {
  changeSource: (next: Source) => void
  children: ReactNode
  dialogs: ReactNode
  elapsed: number
  openIncident: (event: Incident) => void
  onSearch: () => void
}) {
  const { health, checkHealth } = useHealth()
  const drawerButton = useRef<HTMLButtonElement>(null)
  const drawerPanel = useRef<HTMLDivElement>(null)
  const previousPage = useRef(page)
  useEffect(() => {
    if (page !== previousPage.current) {
      previousPage.current = page
      document.getElementById('content')?.focus({ preventScroll: true })
    }
  }, [page])
  const access = useAccess()
  const local = source === 'local'
  const [collapsed, setCollapsed] = useState(false)
  const [drawer, setDrawer] = useState(false)
  const [help, setHelp] = useState(false)
  const [read, setRead] = useState('')
  const alertIds = (alerts ?? active).map((event) => event.id).join(',')
  const toggleLabel = collapsed ? 'Expand sidebar' : 'Collapse sidebar'
  function navigate(next: Page) {
    setDrawer(false)
    setHelp(false)
    go(next)
  }
  function showGuide() {
    setDrawer(false)
    setHelp(true)
  }
  const nav = { source, active, alerts, page, go: navigate, onHelp: showGuide, health, checkHealth }
  useEffect(() => {
    function shortcut(e: KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        if (!document.querySelector('[role="dialog"], [role="menu"]')) onSearch()
      }
    }
    window.addEventListener('keydown', shortcut)
    return () => window.removeEventListener('keydown', shortcut)
  }, [onSearch])

  return (
    <div className={cn('app-frame', collapsed && 'collapsed')}>
      <a
        href="#content"
        onClick={(event) => {
          event.preventDefault()
          document.getElementById('content')?.focus()
        }}
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded-md focus:bg-card focus:p-3"
      >
        Skip to content
      </a>
      <Sidebar {...nav} collapsed={collapsed} />
      <Dialog open={drawer} onOpenChange={setDrawer}>
        <DialogContent
          ref={drawerPanel}
          onOpenAutoFocus={(event) => {
            // Radix skips links by default and would focus the Documentation tooltip.
            const activeLink =
              drawerPanel.current?.querySelector<HTMLAnchorElement>('a[aria-current="page"]')
            if (activeLink) {
              event.preventDefault()
              activeLink.focus()
            }
          }}
          onCloseAutoFocus={(event) => {
            event.preventDefault()
            if (document.activeElement === document.body) drawerButton.current?.focus()
          }}
          showCloseButton={false}
          className="top-0 left-0 h-dvh w-64 translate-0 gap-0 rounded-none border-0 p-0"
        >
          <DialogTitle className="sr-only">Navigation</DialogTitle>
          <DialogDescription className="sr-only">Choose a dashboard page.</DialogDescription>
          <Sidebar {...nav} collapsed={false} mobile />
          <Button
            variant="ghost"
            className="absolute top-4 right-2"
            size="icon-sm"
            aria-label="Close navigation"
            onClick={() => setDrawer(false)}
          >
            <X />
          </Button>
        </DialogContent>
      </Dialog>
      <div className="main-column">
        <header className="topbar">
          <Hint text={toggleLabel} side="bottom">
            <Button
              aria-label={toggleLabel}
              size="icon-sm"
              variant="ghost"
              className="collapse-button"
              onClick={() => setCollapsed((v) => !v)}
            >
              <PanelLeft className="size-[18px]" />
            </Button>
          </Hint>
          <Button
            size="icon-sm"
            variant="ghost"
            ref={drawerButton}
            aria-label="Open navigation"
            aria-haspopup="dialog"
            aria-expanded={drawer}
            className="drawer-button"
            onClick={() => setDrawer(true)}
          >
            <Menu className="size-5" />
          </Button>
          <a
            href="#overview"
            className="mr-1 shrink-0 min-[1121px]:hidden"
            aria-label="Dashboard home"
            onClick={(event) => {
              event.preventDefault()
              navigate('overview')
            }}
          >
            <img src="/pulse.svg" width="30" height="28" alt="" />
          </a>
          <div className="bar-divider" />
          <button
            aria-label="Search"
            aria-keyshortcuts="Control+k Meta+k"
            aria-haspopup="dialog"
            className="search-trigger"
            onClick={onSearch}
          >
            <SearchIcon size={17} />
            <span>{local ? 'Search pages, processes...' : 'Search servers, incidents...'}</span>
            <kbd>{/Mac|iPhone|iPad/.test(navigator.platform) ? '⌘' : 'Ctrl'} K</kbd>
          </button>
          <span className="grow" />
          {demoMode || page === 'simulator' ? (
            <button onClick={showGuide} className="sim-label">
              <FlaskConical size={14} />
              Simulation only
            </button>
          ) : page === 'devices' || page === 'deployments' ? (
            <span className="sim-label local-source">
              <Laptop size={15} />
              API workspace
            </span>
          ) : localAllowed ? (
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <button
                  className={cn('sim-label', local && 'local-source')}
                  aria-label={'Data source, ' + (local ? 'Local host' : 'Simulated data')}
                >
                  {local ? <Laptop size={15} /> : <FlaskConical size={14} />}
                  {local ? 'Local host' : 'Simulated data'}
                  <ChevronDown size={13} />
                </button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" className="w-60" sideOffset={10}>
                <DropdownMenuLabel>Data source</DropdownMenuLabel>
                <DropdownMenuSeparator />
                <DropdownMenuItem onSelect={() => changeSource('local')}>
                  <Laptop />
                  <span>
                    Local host
                    <small className="block text-muted-foreground">Machine running the API</small>
                  </span>
                </DropdownMenuItem>
                <DropdownMenuItem onSelect={() => changeSource('simulated')}>
                  <FlaskConical />
                  <span>
                    Simulated data
                    <small className="block text-muted-foreground">24 example servers</small>
                  </span>
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          ) : (
            <button onClick={showGuide} className="sim-label">
              <FlaskConical size={14} />
              Simulated data
            </button>
          )}
          <span className="bar-divider" />
          <DropdownMenu
            onOpenChange={(open) => {
              if (open) setRead(alertIds)
            }}
          >
            <DropdownMenuTrigger asChild>
              <Button variant="ghost" size="icon-sm" aria-label="Notifications" className="relative">
                <Bell className="size-[18px]" />
                {alertIds !== read && alertIds.length > 0 && (
                  <i className="absolute top-1 right-1 size-2 rounded-full bg-blue-400 ring-2 ring-background" />
                )}
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" sideOffset={11} className="w-72">
              <DropdownMenuLabel>
                {local ? 'Local monitoring' : 'Active demo incidents'}
              </DropdownMenuLabel>
              <DropdownMenuSeparator />
              {alerts?.map((alert) => (
                <DropdownMenuItem key={alert.id} onSelect={() => navigate('incidents')}>
                  <i className={cn('dot', alert.critical ? 'bg-rose-400' : 'bg-amber-400')} />
                  {alert.title}
                  <small className="ml-auto text-muted-foreground">{alert.id}</small>
                </DropdownMenuItem>
              ))}
              {active.length === 0 && !alerts?.length && (
                <p className="p-2 text-sm text-muted-foreground">
                  {local
                    ? incidentOffline
                      ? 'Incident service unavailable.'
                      : alerts
                        ? 'No active local incidents.'
                        : 'Checking local alerts…'
                    : 'No active incidents in this environment.'}
                </p>
              )}
              {active.map((event) => (
                <DropdownMenuItem key={event.id} onSelect={() => openIncident(event)}>
                  <i
                    className={cn('dot', event.severity === 'Critical' ? 'bg-rose-400' : 'bg-amber-400')}
                  />
                  {event.title}
                  <small className="ml-auto text-muted-foreground">
                    {age(event.minutesAgo + elapsed)}
                  </small>
                </DropdownMenuItem>
              ))}
              <DropdownMenuSeparator />
              <DropdownMenuItem onSelect={() => navigate('incidents')}>
                {local ? 'Local incident history' : 'Incident history'}
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <button className="flex items-center gap-2 rounded-full" aria-label="User menu">
                {local ? (
                  <span className="avatar">
                    <Laptop size={16} />
                  </span>
                ) : (
                  <span className="avatar">JD</span>
                )}
                <ChevronDown size={14} className="hidden text-muted-foreground sm:block" />
              </button>
            </DropdownMenuTrigger>
            <DropdownMenuContent sideOffset={11} align="end" className="w-48">
              <DropdownMenuLabel>
                {access.protected ? (
                  access.admin ? (
                    'Admin'
                  ) : (
                    'Viewer · read only'
                  )
                ) : local ? (
                  'Local workspace'
                ) : (
                  <>
                    Jordan Davis <small className="ml-1 text-muted-foreground">Demo</small>
                  </>
                )}
              </DropdownMenuLabel>
              <DropdownMenuSeparator />
              <DropdownMenuItem onSelect={() => navigate('settings')}>
                <Settings />
                Settings
              </DropdownMenuItem>
              <DropdownMenuItem onSelect={showGuide}>
                <CircleHelp />
                Dashboard guide
              </DropdownMenuItem>
              {access.protected && (
                <DropdownMenuItem onSelect={access.logout}>
                  <LogOut />
                  Sign out
                </DropdownMenuItem>
              )}
            </DropdownMenuContent>
          </DropdownMenu>
        </header>
        <main id="content" aria-label={pages[page].name} tabIndex={-1}>
          {page === 'costs' || page === 'analytics' || page === 'devices' || page === 'deployments' ? (
            <ReportingPage page={page} local={local} />
          ) : (
            children
          )}
        </main>
      </div>
      {dialogs}
      {help && (
        <Modal
          title="Dashboard guide"
          description="CloudPulse AI · Phase 8"
          onClose={() => setHelp(false)}
        >
          <section className="space-y-3 text-sm leading-relaxed text-muted-foreground">
            <h2>Keyboard controls</h2>
            <p>
              Press Tab to reach Skip to content. Use Ctrl K or ⌘ K to search, choose a result with the
              arrow keys and press Enter to open it. Escape closes a dialog.
            </p>
            {localAllowed && (
              <>
                {demoMode ? (
                  <>
                    <h2>Local demo</h2>
                    <p>
                      The demo uses a temporary sandbox and never samples your computer. Deployments
                      shows example releases and real requests to this demo API. Stopping the server
                      clears the sandbox.
                    </p>
                  </>
                ) : (
                  <>
                    <h2>Devices and deployments</h2>
                    <p>
                      Devices shows the computers enrolled with this API. Deployments lists verified
                      running revisions and recent request traces. Both pages use the connected API even
                      in demo mode.
                    </p>
                  </>
                )}
                <h2>Cost Optimization</h2>
                <p>
                  Explore the sample AWS bill or import an authorized CSV on this computer. Select a
                  service to filter its spend. Savings are estimates and no resources are changed.
                </p>
                <h2>Analytics</h2>
                <p>
                  Use the example to explore trends and forecasts.{' '}
                  {!demoMode && 'Switch to Local host for recorded performance and incident reports. '}
                  Export CSV uses the selected filters.
                </p>
                <h2>AI Assistant</h2>
                <p>
                  {demoMode
                    ? 'Choose an example or a sandbox run.'
                    : 'Choose an example, a sandbox run or a local incident.'}{' '}
                  Select a numbered citation to see the supporting record.{' '}
                  {!demoMode && 'Only the optional AI draft uses a local model.'}
                </p>
                <h2>Anomaly Detection</h2>
                <p>
                  {!demoMode && 'The local model needs 60 earlier readings to learn a baseline. '}Use
                  Evaluation to compare the model with the default alert rules on a labeled simulation.
                  Only alert rules open incidents.
                </p>
                <h2>Failure Simulator</h2>
                <p>
                  Choose a sandbox service and start a timed simulation. The monitor checks synthetic
                  readings every two seconds. Open History to acknowledge an incident, then explore Logs
                  and Email. A run ends automatically even if you close the tab.
                </p>
              </>
            )}
            {local ? (
              <>
                <h2>Local monitoring</h2>
                <p>
                  Every five seconds the API samples the computer it runs on. Use the source menu to
                  explore a separate simulated fleet. Open Incidents to edit alert rules and review
                  events for this computer.
                </p>
                <p>
                  The charts show recorded history only. CPU and network readings need two samples. A
                  dash indicates unavailable data.
                </p>
                <h2>Reading the numbers</h2>
                <p>
                  One busy CPU core is 100% on the Processes page. The CPU chart averages across all
                  cores. API timing measures CloudPulse itself. Idle intervals have no latency or error
                  rate.
                </p>
                <h2>Privacy</h2>
                <p>
                  Hardware and API metrics stay in the selected local database for up to seven days of
                  active collection. The current process list is held in memory. Pausing freezes the
                  view. Stop the server with Ctrl+C to stop collection.
                </p>
              </>
            ) : (
              <>
                <p>
                  The example fleet and incidents on its Overview page are simulated in this browser. No
                  cloud accounts or external machines are connected.
                </p>
                <h2>Explore the fleet</h2>
                <p>
                  Filter by environment to update the server counts, charts and incident list. The time
                  range applies to charts. CPU, memory and response time are server averages. Network
                  traffic adds up the selected servers.
                </p>
                <p>
                  Hover over a chart or use its arrow keys to inspect readings. Use the expand button to
                  see the range minimum and maximum.
                </p>
                <h2>Control the demo</h2>
                <p>
                  Select Live to pause updates. Refresh takes one new reading, even while paused. Use
                  Ctrl K or ⌘ K to search all environments.
                </p>
                <p>
                  The API status is a real health check. Select it to check again.{' '}
                  {!demoMode &&
                    'For live readings, run the local app on your machine and choose Local host.'}
                </p>
              </>
            )}
          </section>
          <Button onClick={() => navigate('settings')}>Dashboard settings</Button>
        </Modal>
      )}
    </div>
  )
}
