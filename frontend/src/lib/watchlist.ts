import { useCallback, useSyncExternalStore } from 'react'

import { t } from './i18n'

// Personal watch terms live only in this browser (localStorage), never on the server.
const KEY = 'newspulse.watchlist.v1'
export const MAX_TERMS = 5
const listeners = new Set<() => void>()

function read(): string[] {
  try {
    const parsed: unknown = JSON.parse(localStorage.getItem(KEY) ?? '[]')
    return Array.isArray(parsed) ? parsed.filter((t): t is string => typeof t === 'string').slice(0, MAX_TERMS) : []
  } catch {
    return []
  }
}

let snapshot = read()

function write(terms: string[]) {
  snapshot = terms
  try {
    localStorage.setItem(KEY, JSON.stringify(terms))
  } catch {
    /* storage full or blocked: keep the in-memory list for this session */
  }
  listeners.forEach((l) => l())
}

function subscribe(listener: () => void) {
  listeners.add(listener)
  const onStorage = (e: StorageEvent) => {
    if (e.key === KEY) {
      snapshot = read()
      listener()
    }
  }
  window.addEventListener('storage', onStorage)
  return () => {
    listeners.delete(listener)
    window.removeEventListener('storage', onStorage)
  }
}

export function normalizeTerm(raw: string): string {
  return raw.replace(/\s+/g, ' ').trim().slice(0, 60)
}

export function useWatchlist() {
  const terms = useSyncExternalStore(subscribe, () => snapshot, () => [] as string[])
  const add = useCallback((raw: string): string | null => {
    const term = normalizeTerm(raw)
    if (term.length < 2) return t('Enter at least 2 characters.')
    if (snapshot.some((x) => x.toLowerCase() === term.toLowerCase())) return t('“{term}” is already on your watchlist.', { term })
    if (snapshot.length >= MAX_TERMS) return t('You can watch up to {n} terms. Remove one first.', { n: MAX_TERMS })
    write([...snapshot, term])
    return null
  }, [])
  const remove = useCallback((term: string) => write(snapshot.filter((t) => t !== term)), [])
  const restore = useCallback((term: string, index: number) => {
    if (snapshot.includes(term) || snapshot.length >= MAX_TERMS) return
    const next = [...snapshot]
    next.splice(index, 0, term)
    write(next)
  }, [])
  return { terms, add, remove, restore }
}
