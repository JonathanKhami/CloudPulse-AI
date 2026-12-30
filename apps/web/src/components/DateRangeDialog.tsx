import { useState } from 'react'
import { Modal } from '@/components/Controls'
import { Button } from '@/components/ui/button'
import { day, recent } from '@/lib/dates'

type Period = { start: string; end: string }

export function DateRangeDialog({
  data,
  apply,
  close,
}: {
  data: Period & { available_start: string; available_end: string }
  apply: (value: Period) => void
  close: () => void
}) {
  const { available_start: min, available_end: max } = data
  const [start, from] = useState(data.start)
  const [end, to] = useState(data.end)
  const valid = start.length === 10 && end.length === 10 && start >= min && start <= end && end <= max
  return (
    <Modal title="Date range" description="Include both dates, in UTC." onClose={close}>
      <form
        className="grid gap-5"
        onSubmit={(e) => {
          e.preventDefault()
          if (valid) apply({ start, end })
        }}
      >
        <div className="flex flex-wrap gap-2">
          {[7, 30]
            .filter((n) => recent(max, n) >= min)
            .map((n) => (
              <Button
                key={n}
                variant="outline"
                type="button"
                size="sm"
                onClick={() => {
                  from(recent(max, n))
                  to(max)
                }}
              >
                Last {n} days
              </Button>
            ))}
          <Button
            variant="outline"
            type="button"
            size="sm"
            onClick={() => {
              from(min)
              to(max)
            }}
          >
            Full range
          </Button>
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          {(
            [
              ['Start date', start, from],
              ['End date', end, to],
            ] as const
          ).map(([name, value, set]) => (
            <label key={name} className="grid gap-2 text-[13px]">
              {name}
              <input
                type="date"
                className="min-w-0 rounded-md border bg-background p-2"
                min={min}
                max={max}
                required
                value={value}
                onChange={(e) => set(e.target.value)}
              />
            </label>
          ))}
        </div>
        {!valid && (
          <p role="alert" className="text-sm text-amber-300">
            Choose a start and end in order, from {day(min, true)} through {day(max, true)}.
          </p>
        )}
        <div className="flex justify-end gap-2">
          <Button type="button" variant="ghost" onClick={close}>
            Cancel
          </Button>
          <Button type="submit" disabled={!valid}>
            Apply dates
          </Button>
        </div>
      </form>
    </Modal>
  )
}
