import { useSyncExternalStore } from "react"

const MOBILE_BREAKPOINT = 768
const QUERY = `(max-width: ${MOBILE_BREAKPOINT - 1}px)`

function subscribe(notify: () => void) {
  const mql = window.matchMedia(QUERY)
  mql.addEventListener("change", notify)
  return () => mql.removeEventListener("change", notify)
}

/** True below the mobile breakpoint; follows window resizes without an extra render. */
export function useIsMobile() {
  return useSyncExternalStore(
    subscribe,
    () => window.matchMedia(QUERY).matches,
    () => false
  )
}
