import { lazy, Suspense } from 'react'
import { localAllowed } from '@/components/navigation'

const Assistant = lazy(() => import('./Assistant'))

export function AssistantPanel({ local }: { local: boolean }) {
  if (!localAllowed)
    return (
      <section className="panel p-6">
        <h2>Open the assistant on your computer</h2>
        <p className="section-note mt-2">
          The assistant uses the local incident database. Start CloudPulse with{' '}
          <code>python3 scripts/dev.py</code> and open AI Assistant on localhost.
        </p>
      </section>
    )
  return (
    <Suspense fallback={<p role="status">Loading assistant…</p>}>
      <Assistant local={local} />
    </Suspense>
  )
}
