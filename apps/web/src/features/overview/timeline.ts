// Long history windows are downsampled. Use their usual spacing to distinguish
// a real break in collection from intentionally skipped points.
export function withGaps<T extends { time: number }>(points: T[]): (T | { time: number })[] {
  if (points.length < 2) return points
  const intervals = points
    .slice(1)
    .map((p, i) => p.time - points[i].time)
    .sort((a, b) => a - b)
  const spacing = points.length < 4 ? 5000 : intervals[Math.floor(intervals.length / 2)]
  const maxGap = Math.max(15000, spacing * 3)
  const visible: (T | { time: number })[] = []
  for (const point of points) {
    const last = visible.at(-1)
    if (last && point.time - last.time > maxGap) visible.push({ time: (last.time + point.time) / 2 })
    visible.push(point)
  }
  return visible
}
