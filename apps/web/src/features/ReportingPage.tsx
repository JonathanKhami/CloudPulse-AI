import { useAccess } from '@/hooks/useAccess'
import { lazy, memo, Suspense } from 'react'
import { localAllowed, pages } from '@/components/navigation'

const Devices = lazy(() => import('./devices/Devices'))
const Deployments = lazy(() => import('./deployments/Deployments'))
const Costs = lazy(() => import('./costs/Costs'))
const Analytics = lazy(() => import('./analytics/Analytics'))

// Live telemetry updates in the shell should not redraw a historical report.
export const ReportingPage = memo(function ReportingPage({
  page,
  local,
}: {
  page: 'analytics' | 'costs' | 'devices' | 'deployments'
  local: boolean
}) {
  const { admin } = useAccess()
  if (!localAllowed)
    return (
      <>
        <h1>{pages[page].name}</h1>
        <section className="panel p-6">
          <h2>
            {page === 'devices' || page === 'deployments'
              ? 'Open this page locally'
              : 'Open reports on your computer'}
          </h2>
          <p className="section-note mt-2">
            This page uses the local API. Start CloudPulse with <code>python3 scripts/dev.py</code> and
            open {pages[page].name} on localhost.
          </p>
        </section>
      </>
    )
  return (
    <Suspense fallback={<p role="status">Loading {pages[page].name}…</p>}>
      {page === 'devices' ? (
        <Devices admin={admin} />
      ) : page === 'deployments' ? (
        <Deployments admin={admin} />
      ) : page === 'costs' ? (
        <Costs />
      ) : (
        <Analytics local={local} />
      )}
    </Suspense>
  )
})
