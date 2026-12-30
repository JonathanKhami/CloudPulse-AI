const short = new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' })
const long = new Intl.DateTimeFormat('en-US', {
  month: 'short',
  day: 'numeric',
  year: 'numeric',
  timeZone: 'UTC',
})
export const day = (date: string, year = false) => (year ? long : short).format(Date.parse(date))

export function recent(end: string, days: number) {
  return new Date(Date.parse(end) - (days - 1) * 86400000).toISOString().slice(0, 10)
}
