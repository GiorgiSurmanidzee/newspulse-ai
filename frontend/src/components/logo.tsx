/** Original NewsPulse mark: a folded page whose bottom edge becomes a pulse line. */
export function LogoMark({ className = 'size-8' }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" className={className} aria-hidden="true" focusable="false">
      <rect width="32" height="32" rx="8" fill="#2563EB" />
      <path d="M9 7h10l5 5v6" fill="none" stroke="#fff" strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
      <path d="M19 7v5h5" fill="none" stroke="#fff" strokeWidth="2" strokeLinejoin="round" />
      <path d="M9 7v9" stroke="#fff" strokeWidth="2" strokeLinecap="round" />
      <path
        d="M6 21h6l2-4 3 8 2.5-5H26"
        fill="none"
        stroke="#10B981"
        strokeWidth="2.25"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}

export function Logo() {
  return (
    <span className="flex items-center gap-2.5">
      <LogoMark className="size-8! shrink-0" />
      <span className="truncate text-lg font-semibold tracking-tight text-white group-data-[collapsible=icon]:hidden">
        NewsPulse <span className="text-[#60a5fa]">AI</span>
      </span>
    </span>
  )
}
