import { useQuery } from '@tanstack/react-query'
import { CornerDownLeft, Newspaper, Search, Tags } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router'

import { NAV } from '@/components/layout'
import { Button } from '@/components/ui/button'
import {
  Command,
  CommandDialog,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
  CommandSeparator,
  CommandShortcut,
} from '@/components/ui/command'
import { api } from '@/lib/api'
import { formatNumber } from '@/lib/format'
import { t, tData } from '@/lib/i18n'

const IS_MAC = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent)
const MOD = IS_MAC ? '⌘' : 'Ctrl'

function Kbd({ children }: { children: React.ReactNode }) {
  return (
    <kbd className="pointer-events-none inline-flex h-5 min-w-5 items-center justify-center gap-0.5 rounded border bg-muted px-1 font-sans text-[11px] font-medium text-muted-foreground">
      {children}
    </kbd>
  )
}

/** Ctrl/⌘ K: jump to a page or keyword, or search the news feed for what was typed. */
export function CommandMenu() {
  const [open, setOpen] = useState(false)
  const [text, setText] = useState('')
  const navigate = useNavigate()
  const keywords = useQuery({ queryKey: ['keywords'], queryFn: ({ signal }) => api.keywords(signal), enabled: open })

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key.toLowerCase() === 'k' && (e.metaKey || e.ctrlKey)) {
        e.preventDefault()
        setOpen((v) => !v)
      }
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [])

  const onOpenChange = (next: boolean) => {
    setOpen(next)
    if (!next) setText('')
  }
  const go = (to: string) => {
    onOpenChange(false)
    navigate(to)
  }
  const query = text.trim()

  return (
    <>
      <Button
        variant="outline"
        onClick={() => setOpen(true)}
        className="h-9 gap-2 rounded-lg bg-muted/40 px-2.5 font-normal text-muted-foreground shadow-none hover:bg-muted sm:w-64 sm:justify-start lg:w-80"
        aria-label={t('Open quick search')}
        aria-keyshortcuts={IS_MAC ? 'Meta+K' : 'Control+K'}
      >
        <Search aria-hidden="true" />
        <span className="hidden sm:inline">{t('Search…')}</span>
        <span className="ml-auto hidden items-center gap-0.5 sm:inline-flex" aria-hidden="true">
          <Kbd>{MOD}</Kbd>
          <Kbd>K</Kbd>
        </span>
      </Button>
      <CommandDialog
        open={open}
        onOpenChange={onOpenChange}
        title={t('Quick search')}
        description={t('Go to a page or keyword, or search articles.')}
        className="top-[15%] w-[calc(100%-2rem)] max-w-xl shadow-2xl sm:max-w-xl"
      >
        <Command className="p-0">
          <CommandInput placeholder={t('Type a page, keyword or search term…')} value={text} onValueChange={setText} />
          <CommandList className="max-h-[min(60vh,420px)] p-1.5">
            <CommandEmpty>
              <p className="font-medium text-foreground">{t('Nothing matches.')}</p>
              {query.length > 0 && query.length < 2 && (
                <p className="mt-1 text-muted-foreground">{t('Type at least 2 characters to search articles.')}</p>
              )}
            </CommandEmpty>
            {query.length >= 2 && (
              <CommandGroup heading={t('Articles')}>
                <CommandItem value={`search ${query}`} onSelect={() => go(`/news?q=${encodeURIComponent(query)}`)}>
                  <span className="flex size-7 shrink-0 items-center justify-center rounded-md bg-primary/10 text-primary">
                    <Newspaper aria-hidden="true" />
                  </span>
                  <span className="min-w-0 truncate">{t('Search articles for „{q}“', { q: query })}</span>
                  <CommandShortcut>
                    <CornerDownLeft className="size-3.5" aria-hidden="true" />
                  </CommandShortcut>
                </CommandItem>
              </CommandGroup>
            )}
            <CommandGroup heading={t('Pages')}>
              {NAV.map(({ to, label, icon: Icon }) => (
                <CommandItem key={to} value={`${t(label)} ${label}`} onSelect={() => go(to)}>
                  <span className="flex size-7 shrink-0 items-center justify-center rounded-md border bg-background">
                    <Icon aria-hidden="true" />
                  </span>
                  {t(label)}
                </CommandItem>
              ))}
            </CommandGroup>
            {keywords.data && keywords.data.length > 0 && (
              <>
                <CommandSeparator className="my-1" />
                <CommandGroup heading={t('Monitored keywords')}>
                  {keywords.data.map((k) => (
                    <CommandItem
                      key={k.slug}
                      value={`${tData(k.term)} ${k.term} ${k.aliases.join(' ')}`}
                      onSelect={() => go(`/keywords?k=${k.slug}`)}
                    >
                      <span className="flex size-7 shrink-0 items-center justify-center rounded-md border bg-background">
                        <Tags aria-hidden="true" />
                      </span>
                      <span className="min-w-0 truncate">{tData(k.term)}</span>
                      <CommandShortcut className="tracking-normal tabular-nums">
                        {t('{n} in 7 days', { n: formatNumber(k.mentions_7d) })}
                      </CommandShortcut>
                    </CommandItem>
                  ))}
                </CommandGroup>
              </>
            )}
          </CommandList>
          <div className="hidden items-center gap-4 border-t bg-muted/40 px-4 py-2.5 text-xs text-muted-foreground sm:flex" aria-hidden="true">
            <span className="inline-flex items-center gap-1.5">
              <Kbd>↑</Kbd>
              <Kbd>↓</Kbd>
              {t('to navigate')}
            </span>
            <span className="inline-flex items-center gap-1.5">
              <Kbd>↵</Kbd>
              {t('to open')}
            </span>
            <span className="inline-flex items-center gap-1.5">
              <Kbd>Esc</Kbd>
              {t('to close')}
            </span>
          </div>
        </Command>
      </CommandDialog>
    </>
  )
}
