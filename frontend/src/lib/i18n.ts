// Interface language: Georgian by default, English on request; the choice is kept in
// this browser. English source text is the message key, so a missing Georgian entry
// falls back to English instead of showing a key (and a unit test lists any gaps).
import { useSyncExternalStore } from 'react'

import { KA } from './i18n-ka'

export type Lang = 'ka' | 'en'
export const LANGS: { code: Lang; short: string; name: string }[] = [
  { code: 'ka', short: 'ქარ', name: 'ქართული' },
  { code: 'en', short: 'EN', name: 'English' },
]

const STORAGE_KEY = 'newspulse.lang.v1'
const listeners = new Set<() => void>()

function readStored(): Lang {
  try {
    return localStorage.getItem(STORAGE_KEY) === 'en' ? 'en' : 'ka'
  } catch {
    return 'ka'
  }
}

let current: Lang = readStored()
if (typeof document !== 'undefined') document.documentElement.lang = current

export const getLang = (): Lang => current

export function setLang(lang: Lang) {
  if (lang === current) return
  current = lang
  try {
    localStorage.setItem(STORAGE_KEY, lang)
  } catch {
    /* private mode: the choice lasts for this page view only */
  }
  document.documentElement.lang = lang
  listeners.forEach((notify) => notify())
}

function subscribe(notify: () => void) {
  listeners.add(notify)
  return () => listeners.delete(notify)
}

export const useLang = () => useSyncExternalStore(subscribe, getLang, () => 'ka' as Lang)

/** Translate interface text. `{name}` placeholders are filled from `vars`. */
export function t(text: string, vars?: Record<string, string | number>): string {
  const base = current === 'ka' ? (KA[text] ?? text) : text
  return vars ? base.replace(/\{(\w+)\}/g, (m, key: string) => (key in vars ? String(vars[key]) : m)) : base
}

/** Data labels (keyword names, source notes): translated when known, otherwise unchanged. */
export const tData = (text: string) => (current === 'ka' ? (KA[text] ?? text) : text)
