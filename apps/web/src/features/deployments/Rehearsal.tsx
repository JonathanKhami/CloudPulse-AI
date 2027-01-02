import { useState } from 'react'
import { CheckCircle2, CircleDashed, GitBranch, RotateCcw, XCircle } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

const stages = [
  {
    title: 'v1 is healthy',
    action: 'Simulate failed release',
    note: 'Try a new version that fails its health check.',
  },
  {
    title: 'v2 failed its health check',
    action: 'Roll back to v1',
    note: 'Restore the previous version and verify it responds before recording recovery.',
  },
  {
    title: 'v1 restored and verified',
    action: 'Reset rehearsal',
    note: 'The rollback succeeded. The failed release still needs investigation.',
  },
] as const

const steps = ['Deploy v1', 'Check v2', 'Restore v1']

// This is a teaching aid. Only the separate, private release script can actually roll out an image.
export function Rehearsal() {
  const [index, setIndex] = useState(0)
  const stage = stages[index]
  return (
    <section className="panel p-5" aria-labelledby="rehearse">
      <div className="flex flex-wrap items-center gap-3">
        <h2 id="rehearse" className="flex items-center gap-2">
          <GitBranch className="text-blue-400" size={17} />
          Release rehearsal
        </h2>
        <span className="lab-tag">Simulation</span>
      </div>
      <p className="mt-2 text-xs leading-5 text-muted-foreground">
        This exercise runs in your browser. It never contacts AWS or writes to release history.
      </p>
      <ol className="my-5 grid gap-2 sm:grid-cols-3">
        {steps.map((step, i) => {
          const pending = i > index
          const Icon = pending ? CircleDashed : i === 1 ? XCircle : CheckCircle2
          const state = pending ? 'Pending' : i === 1 ? 'Failed' : 'Healthy'
          return (
            <li
              key={step}
              className="flex items-center gap-3 rounded-lg border bg-background/50 px-4 py-3"
            >
              <Icon
                size={19}
                className={cn(
                  'shrink-0',
                  pending ? 'text-muted-foreground' : i === 1 ? 'text-rose-400' : 'text-emerald-400',
                )}
              />
              <div>
                <div className="font-medium">{step}</div>
                <span className="text-xs text-muted-foreground">{state}</span>
              </div>
            </li>
          )
        })}
      </ol>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div role="status">
          <strong className="font-semibold">{stage.title}</strong>
          <p className="mt-1 text-xs leading-5 text-muted-foreground">{stage.note}</p>
        </div>
        <Button
          variant={index === 2 ? 'outline' : 'default'}
          onClick={() => setIndex((index + 1) % stages.length)}
        >
          {index === 0 ? <GitBranch /> : <RotateCcw />}
          {stage.action}
        </Button>
      </div>
    </section>
  )
}
