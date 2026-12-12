import {
  Activity,
  BarChart3,
  FileText,
  LayoutDashboard,
  Menu,
  Newspaper,
  Radio,
  Search,
  Tags,
} from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Link, NavLink, Outlet, ScrollRestoration, useLocation } from 'react-router'

import { Logo } from '@/components/logo'
import { Button } from '@/components/ui/button'
import { Sheet, SheetContent, SheetDescription, SheetTitle, SheetTrigger } from '@/components/ui/sheet'
import { API_URL } from '@/lib/api'
import { cn } from '@/lib/utils'

export const NAV = [
  { to: '/', label: 'Overview', icon: LayoutDashboard },
  { to: '/news', label: 'News Feed', icon: Newspaper },
  { to: '/keywords', label: 'Keyword Monitoring', icon: Tags },
  { to: '/analytics', label: 'Analytics', icon: BarChart3 },
  { to: '/reports', label: 'AI Reports', icon: FileText },
  { to: '/search', label: 'AI Search', icon: Search },
  { to: '/sources', label: 'Sources', icon: Radio },
  { to: '/logs', label: 'Automation Logs', icon: Activity },
] as const

function NavItems({ onNavigate }: { onNavigate?: () => void }) {
  return (
    <nav aria-label="Main">
      <ul className="space-y-1">
        {NAV.map(({ to, label, icon: Icon }) => (
          <li key={to}>
            <NavLink
              to={to}
              end={to === '/'}
              onClick={onNavigate}
              className={({ isActive }) =>
                cn(
                  'flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium transition-colors',
                  'focus-visible:ring-2 focus-visible:ring-sidebar-ring focus-visible:outline-none',
                  isActive
                    ? 'bg-sidebar-primary text-sidebar-primary-foreground'
                    : 'text-sidebar-foreground hover:bg-sidebar-accent hover:text-sidebar-accent-foreground',
                )
              }
            >
              <Icon className="size-4" aria-hidden="true" />
              {label}
            </NavLink>
          </li>
        ))}
      </ul>
    </nav>
  )
}

function SidebarFooter() {
  return (
    <div className="space-y-2 border-t border-sidebar-border pt-4 text-xs text-sidebar-foreground/80">
      <p>Georgian media monitoring with open, locally run AI models.</p>
      <div className="flex gap-3">
        <a className="inline-flex items-center gap-1 hover:text-white" href={`${API_URL}/docs`} target="_blank" rel="noopener noreferrer">
          API docs
        </a>
        <a
          className="inline-flex items-center gap-1 hover:text-white"
          href="https://github.com/GiorgiSurmanidzee/newspulse-ai"
          target="_blank"
          rel="noopener noreferrer"
        >
          Source code
        </a>
      </div>
    </div>
  )
}

export function AppLayout() {
  const [open, setOpen] = useState(false)
  const location = useLocation()
  const mainRef = useRef<HTMLElement>(null)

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
    <div className="min-h-dvh bg-background">
      <a
        href="#main"
        className="sr-only z-50 rounded bg-primary px-3 py-2 text-primary-foreground focus:not-sr-only focus:fixed focus:top-2 focus:left-2"
      >
        Skip to content
      </a>
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-64 flex-col gap-6 bg-sidebar p-4 lg:flex">
        <Link to="/" className="rounded-md px-2 py-1 focus-visible:ring-2 focus-visible:ring-sidebar-ring focus-visible:outline-none">
          <Logo />
        </Link>
        <div className="flex-1 overflow-y-auto">
          <NavItems />
        </div>
        <SidebarFooter />
      </aside>

      <header className="sticky top-0 z-20 flex h-14 items-center justify-between bg-sidebar px-4 lg:hidden">
        <Link to="/" aria-label="NewsPulse AI home">
          <Logo />
        </Link>
        <Sheet open={open} onOpenChange={setOpen}>
          <SheetTrigger asChild>
            <Button variant="ghost" size="icon" className="text-white hover:bg-sidebar-accent hover:text-white" aria-label="Open navigation">
              <Menu aria-hidden="true" />
            </Button>
          </SheetTrigger>
          <SheetContent side="left" className="w-72 border-sidebar-border bg-sidebar p-4 text-sidebar-foreground">
            <SheetTitle className="sr-only">Navigation</SheetTitle>
            <SheetDescription className="sr-only">Pages of NewsPulse AI</SheetDescription>
            <div className="mb-6 px-2 pt-1">
              <Logo />
            </div>
            <NavItems onNavigate={() => setOpen(false)} />
            <div className="mt-6">
              <SidebarFooter />
            </div>
          </SheetContent>
        </Sheet>
      </header>

      <main id="main" ref={mainRef} tabIndex={-1} className="outline-none lg:pl-64">
        <div className="mx-auto max-w-7xl px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
          <Outlet />
        </div>
      </main>
      <ScrollRestoration />
    </div>
  )
}

export function PageHeader({ title, description, actions }: { title: string; description?: ReactNode; actions?: ReactNode }) {
  useEffect(() => {
    document.title = `${title} · NewsPulse AI`
  }, [title])
  return (
    <div className="mb-6 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
      <div className="min-w-0">
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {description && <p className="mt-1 max-w-3xl text-sm text-muted-foreground">{description}</p>}
      </div>
      {actions && <div className="flex shrink-0 flex-wrap gap-2">{actions}</div>}
    </div>
  )
}
