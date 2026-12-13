import { Activity, BarChart3, BookOpen, Code2, FileText, Layers, LayoutDashboard, Newspaper, Radio, Search, Tags, type LucideIcon } from 'lucide-react'
import { Fragment, useEffect, useRef, type ReactNode } from 'react'
import { Link, NavLink, Outlet, ScrollRestoration, useLocation } from 'react-router'

import { CommandMenu } from '@/components/command-menu'
import { Logo } from '@/components/logo'
import {
  Breadcrumb,
  BreadcrumbItem,
  BreadcrumbLink,
  BreadcrumbList,
  BreadcrumbPage,
  BreadcrumbSeparator,
} from '@/components/ui/breadcrumb'
import { Separator } from '@/components/ui/separator'
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarInset,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarProvider,
  SidebarRail,
  SidebarTrigger,
  useSidebar,
} from '@/components/ui/sidebar'
import { API_URL } from '@/lib/api'
import { LANGS, setLang, t, useLang } from '@/lib/i18n'
import { cn } from '@/lib/utils'

type NavItem = { to: string; label: string; icon: LucideIcon }

export const NAV_GROUPS: { label: string; items: NavItem[] }[] = [
  {
    label: 'Monitor',
    items: [
      { to: '/', label: 'Overview', icon: LayoutDashboard },
      { to: '/news', label: 'News Feed', icon: Newspaper },
      { to: '/stories', label: 'Story Intelligence', icon: Layers },
      { to: '/keywords', label: 'Keyword Monitoring', icon: Tags },
    ],
  },
  {
    label: 'Analyse',
    items: [
      { to: '/analytics', label: 'Analytics', icon: BarChart3 },
      { to: '/reports', label: 'AI Reports', icon: FileText },
      { to: '/search', label: 'AI Search', icon: Search },
    ],
  },
  {
    label: 'System',
    items: [
      { to: '/sources', label: 'Sources', icon: Radio },
      { to: '/logs', label: 'Automation Logs', icon: Activity },
    ],
  },
]

export const NAV = NAV_GROUPS.flatMap((g) => g.items)

function isActive(pathname: string, to: string) {
  if (to === '/') return pathname === '/'
  if (to === '/news') return pathname === '/news' || pathname.startsWith('/articles/')
  return pathname === to || pathname.startsWith(`${to}/`)
}

function AppSidebar() {
  const { pathname } = useLocation()
  const { isMobile, setOpenMobile } = useSidebar()
  const close = () => isMobile && setOpenMobile(false)
  return (
    <Sidebar collapsible="icon">
      <SidebarHeader>
        <SidebarMenu>
          <SidebarMenuItem>
            <SidebarMenuButton size="lg" asChild tooltip="NewsPulse AI">
              <Link to="/" onClick={close} aria-label={t('NewsPulse AI home')}>
                <Logo />
              </Link>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarHeader>
      <SidebarContent>
        {NAV_GROUPS.map((group) => (
          <SidebarGroup key={group.label}>
            <SidebarGroupLabel>{t(group.label)}</SidebarGroupLabel>
            <SidebarGroupContent>
              <SidebarMenu>
                {group.items.map(({ to, label, icon: Icon }) => (
                  <SidebarMenuItem key={to}>
                    <SidebarMenuButton asChild isActive={isActive(pathname, to)} tooltip={t(label)}>
                      <NavLink to={to} end={to === '/'} onClick={close}>
                        <Icon aria-hidden="true" />
                        <span>{t(label)}</span>
                      </NavLink>
                    </SidebarMenuButton>
                  </SidebarMenuItem>
                ))}
              </SidebarMenu>
            </SidebarGroupContent>
          </SidebarGroup>
        ))}
      </SidebarContent>
      <SidebarFooter>
        <SidebarMenu>
          <SidebarMenuItem>
            <SidebarMenuButton asChild size="sm" tooltip={t('API docs')}>
              <a href={`${API_URL}/docs`} target="_blank" rel="noopener noreferrer">
                <BookOpen aria-hidden="true" />
                <span>{t('API docs')}</span>
              </a>
            </SidebarMenuButton>
          </SidebarMenuItem>
          <SidebarMenuItem>
            <SidebarMenuButton asChild size="sm" tooltip={t('Source code')}>
              <a href="https://github.com/GiorgiSurmanidzee/newspulse-ai" target="_blank" rel="noopener noreferrer">
                <Code2 aria-hidden="true" />
                <span>{t('Source code')}</span>
              </a>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
        <p className="px-2 text-xs leading-relaxed text-sidebar-foreground group-data-[collapsible=icon]:hidden">
          {t('Monitoring Georgian news media.')}
        </p>
      </SidebarFooter>
      <SidebarRail />
    </Sidebar>
  )
}

/** Georgian / English switch. */
export function LanguageSwitch({ className }: { className?: string }) {
  const lang = useLang()
  return (
    <div role="group" aria-label={t('Interface language')} className={cn('inline-flex rounded-md border bg-muted/50 p-0.5', className)}>
      {LANGS.map((l) => (
        <button
          key={l.code}
          type="button"
          lang={l.code}
          aria-pressed={lang === l.code}
          aria-label={l.name}
          onClick={() => setLang(l.code)}
          className={cn(
            'rounded px-2.5 py-1 text-xs font-medium transition-colors focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none',
            lang === l.code ? 'bg-background text-foreground shadow-xs' : 'text-muted-foreground hover:text-foreground',
          )}
        >
          {l.short}
        </button>
      ))}
    </div>
  )
}

function useCrumbs(): { label: string; to?: string }[] {
  const { pathname } = useLocation()
  if (pathname.startsWith('/articles/')) return [{ label: t('News Feed'), to: '/news' }, { label: t('article') }]
  if (/^\/stories\/\d+/.test(pathname)) return [{ label: t('Story Intelligence'), to: '/stories' }, { label: t('story') }]
  if (/^\/logs\/\d+/.test(pathname)) return [{ label: t('Automation Logs'), to: '/logs' }, { label: t('run') }]
  if (/^\/reports\/\d+/.test(pathname)) return [{ label: t('AI Reports') }]
  const item = NAV.find((n) => isActive(pathname, n.to))
  return item ? [{ label: t(item.label) }] : []
}

function SiteHeader() {
  const crumbs = useCrumbs()
  return (
    <header className="sticky top-0 z-20 flex h-14 shrink-0 items-center gap-2 border-b bg-background/90 px-4 backdrop-blur supports-[backdrop-filter]:bg-background/70 lg:px-6">
      <SidebarTrigger className="-ml-1" aria-label={t('Toggle navigation')} />
      <Separator orientation="vertical" className="mx-1 data-[orientation=vertical]:h-4" />
      <Breadcrumb className="hidden min-w-0 sm:block">
        <BreadcrumbList>
          <BreadcrumbItem>
            <BreadcrumbLink asChild>
              <Link to="/">NewsPulse AI</Link>
            </BreadcrumbLink>
          </BreadcrumbItem>
          {crumbs.map((c) => (
            <Fragment key={c.label}>
              <BreadcrumbSeparator />
              <BreadcrumbItem>
                {c.to ? (
                  <BreadcrumbLink asChild>
                    <Link to={c.to}>{c.label}</Link>
                  </BreadcrumbLink>
                ) : (
                  <BreadcrumbPage className="truncate">{c.label}</BreadcrumbPage>
                )}
              </BreadcrumbItem>
            </Fragment>
          ))}
        </BreadcrumbList>
      </Breadcrumb>
      <div className="ml-auto flex items-center gap-2">
        <CommandMenu />
        <LanguageSwitch />
      </div>
    </header>
  )
}

export function AppLayout() {
  const location = useLocation()
  const mainRef = useRef<HTMLDivElement>(null)

  // Move focus to the page on navigation so keyboard and screen-reader users land on the new content.
  const first = useRef(true)
  useEffect(() => {
    if (first.current) {
      first.current = false
      return
    }
    mainRef.current?.focus()
  }, [location.pathname])

  return (
    <SidebarProvider>
      <a
        href="#main"
        className="sr-only z-50 rounded bg-primary px-3 py-2 text-primary-foreground focus:not-sr-only focus:fixed focus:top-2 focus:left-2"
      >
        {t('Skip to content')}
      </a>
      <AppSidebar />
      <SidebarInset className="min-w-0">
        <SiteHeader />
        <div id="main" ref={mainRef} tabIndex={-1} className="outline-none">
          <div className="mx-auto max-w-7xl px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
            <Outlet />
          </div>
        </div>
      </SidebarInset>
      <ScrollRestoration />
    </SidebarProvider>
  )
}

export function PageHeader({ title, description, actions }: { title: string; description?: ReactNode; actions?: ReactNode }) {
  useEffect(() => {
    document.title = `${title} · NewsPulse AI`
  }, [title])
  return (
    <div className="mb-8 flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
      <div className="min-w-0">
        <h1 className="text-page-title">{title}</h1>
        {description && <p className="mt-2 max-w-[70ch] text-[0.90625rem] leading-relaxed text-text-secondary">{description}</p>}
      </div>
      {actions && <div className="flex shrink-0 flex-wrap gap-2">{actions}</div>}
    </div>
  )
}
