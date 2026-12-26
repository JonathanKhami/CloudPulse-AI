import { Clock3 } from 'lucide-react'
import { Choice } from '@/components/Controls'
import { windows, type WindowKey } from '@/data/fleet'

export function TimeRange({
  range,
  onRange,
}: {
  range: WindowKey
  onRange: (value: WindowKey) => void
}) {
  return (
    <Choice<WindowKey>
      name="Time range"
      icon={Clock3}
      value={range}
      choices={Object.keys(windows) as WindowKey[]}
      label={(key) => windows[key].label}
      onChange={onRange}
    />
  )
}
