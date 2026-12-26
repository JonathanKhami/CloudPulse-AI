import { useId } from 'react'

// Isometric line illustrations share one perspective grid. Unique paint IDs
// avoid collisions when several cards are mounted at the same time.
export type Art = 'servers' | 'healthy' | 'alerts' | 'uptime' | 'disk' | 'requests'
const colors: Record<Art, string> = {
  servers: '#4897ff',
  disk: '#29d9a2',
  requests: '#ffad52',
  healthy: '#29d9a2',
  alerts: '#ff9950',
  uptime: '#ad88ff',
}
export function HealthArt({ kind }: { kind: Art }) {
  const id = useId()
  const face = `url(#${id}-face)`
  const side = `url(#${id}-side)`
  return (
    <svg
      className="health-art"
      width="154"
      height="104"
      viewBox="0 0 154 104"
      fill="none"
      color={colors[kind]}
      aria-hidden="true"
    >
      <defs>
        <pattern id={id + '-grid'} width="34" height="18" patternUnits="userSpaceOnUse">
          <path d="M0 0 34 18 M0 18 34 0" stroke="currentColor" strokeWidth=".75" opacity=".35" />
        </pattern>
        <radialGradient id={id + '-fade'}>
          <stop stopColor="white" />
          <stop offset="1" stopColor="white" stopOpacity="0" />
        </radialGradient>
        <linearGradient id={id + '-face'} x1="0" y1="0" x2="0.65" y2="1">
          <stop stopColor="currentColor" stopOpacity=".52" />
          <stop offset="1" stopColor="currentColor" stopOpacity=".1" />
        </linearGradient>
        <linearGradient id={id + '-side'} x1="0" y1="0" x2="0.9" y2=".65">
          <stop stopColor="currentColor" stopOpacity=".2" />
          <stop offset="1" stopColor="currentColor" stopOpacity=".62" />
        </linearGradient>
        <mask id={id + '-mask'}>
          <ellipse cx="97" cy="66" rx="98" ry="59" fill={`url(#${id}-fade)`} />
        </mask>
      </defs>
      <g mask={`url(#${id}-mask)`}>
        <rect width="154" height="104" fill="currentColor" opacity=".075" />
        <rect width="154" height="104" fill={`url(#${id}-grid)`} />
      </g>
      <g fill="currentColor">
        <circle cx="51" cy="45" r="1.35" opacity=".6" />
        <circle cx="136" cy="72" r="1.35" opacity=".75" />
        <circle cx="68" cy="90" r="1.2" opacity=".55" />
        <circle cx="34" cy="72" r="1" opacity=".55" />
        <circle cx="136" cy="36" r="1.1" opacity=".5" />
      </g>
      <g
        transform="translate(96 49)"
        stroke="currentColor"
        strokeWidth="1.3"
        strokeLinejoin="round"
        strokeLinecap="round"
      >
        {kind === 'servers' &&
          [13, 0, -13].map((y) => (
            <g key={y} transform={`translate(0 ${y})`}>
              <path d="M-27 -3 0 -16 27 -3V6L0 20 -27 6Z" fill="#101c34" />
              <path d="M-27 -3 0 10.5 27 -3 0 -16Z" fill={face} />
              <path d="M0 10.5 27 -3V6L0 20Z" fill={side} />
              <path d="M-27 -3 0 10.5V20L-27 6Z" fill="currentColor" fillOpacity=".15" />
              <path d="M-22 4 -14 8" stroke="#75cfff" strokeWidth="1.7" />
              <circle cx="-5" cy="12.7" r=".9" fill="#acddff" stroke="none" />
            </g>
          ))}
        {kind === 'healthy' && (
          <g transform="skewY(-12)">
            <path d="M-18 -22 -1 -31 6 -27 6 30 -1 26Q-24 10 -24 -8V-25Z" fill={side} />
            <path
              d="M-18 -22 Q-5 -22 4 -29 Q15 -20 25 -20V-5Q25 15 4 31Q-18 15 -18 -6Z"
              fill="#0e2530"
            />
            <path d="M-18 -22 Q-5 -22 4 -29 Q15 -20 25 -20V-5Q25 15 4 31Q-18 15 -18 -6Z" fill={face} />
            <path d="M-6 0 1 8 15 -7" stroke="#80ffce" strokeWidth="3.5" />
          </g>
        )}
        {kind === 'alerts' && (
          <g transform="skewY(-10) translate(0 1)">
            <path d="M-22 18 -29 14 Q-32 12 -29 6 L-8 -30 Q-6 -34 -2 -32 L5 -28Z" fill={side} />
            <path d="M-2 -25Q2 -32 6 -24L29 20Q32 27 24 26L-20 20Q-26 19 -22 12Z" fill="#2e211d" />
            <path d="M-2 -25Q2 -32 6 -24L29 20Q32 27 24 26L-20 20Q-26 19 -22 12Z" fill={face} />
            <path d="M3 -9V5" stroke="#ffcb8d" strokeWidth="3.5" />
            <circle cx="3" cy="13" r="2.1" fill="#ffcb8d" stroke="none" />
          </g>
        )}
        {kind === 'disk' &&
          [14, 0, -14].map((y) => (
            <g key={y} transform={`translate(0 ${y})`}>
              <path d="M-25 -3a25 11 0 1 1 50 0v10a25 11 0 1 1 -50 0Z" fill="#0b2b29" />
              <path d="M-25 -3a25 11 0 1 0 50 0v10a25 11 0 1 1 -50 0Z" fill={side} />
              <ellipse cy="-3" rx="25" ry="11" fill={face} />
              <circle cx="-13" cy="11" r="1.3" fill="#adffdd" />
              <circle cx="-8" cy="12.3" r="1" fill="#adffdd" />
            </g>
          ))}
        {kind === 'requests' && (
          <g transform="skewY(-16)">
            <path d="M-27 -21 -21 -25 27 -20 V22L-21 26 -27 20Z" fill={side} />
            <rect x="-21" y="-20" width="48" height="46" rx="3" fill="#301e16" />
            <rect x="-21" y="-20" width="48" height="46" rx="3" fill={face} />
            <path d="M-15 5H-7L-2 -7 5 16 11 2H21" strokeWidth="2.5" stroke="#ffcc91" />
          </g>
        )}
        {kind === 'uptime' && (
          <g transform="skewY(-13)">
            <ellipse cx="-4" cy="-3" rx="23" ry="28" fill={side} />
            <ellipse cx="3" cy="0" rx="23" ry="28" fill="#211e3b" />
            <ellipse cx="3" cy="0" rx="23" ry="28" fill={face} />
            <ellipse cx="3" cy="0" rx="19.5" ry="24" opacity=".6" strokeWidth=".8" />
            <path d="M3 -15 V0 L14 9" stroke="#d1bcff" strokeWidth="2.8" />
            <circle cx="3" r="2" fill="#d1bcff" stroke="none" />
          </g>
        )}
      </g>
    </svg>
  )
}
