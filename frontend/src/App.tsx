import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { createBrowserRouter, Link, RouterProvider, type RouteObject } from 'react-router'

import { AppLayout, PageHeader } from '@/components/layout'
import { TooltipProvider } from '@/components/ui/tooltip'
import { ApiError } from '@/lib/api'

export function makeQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 60_000,
        refetchOnWindowFocus: false,
        // Client errors (404, 422, 429) will not fix themselves; retry only network/server errors.
        retry: (count, error) => count < 2 && !(error instanceof ApiError && error.status >= 400 && error.status < 500),
      },
    },
  })
}

function NotFound() {
  return (
    <div className="py-12">
      <PageHeader title="Page not found" description="This page does not exist." />
      <Link to="/" className="font-medium text-primary hover:underline">
        Go to the overview
      </Link>
    </div>
  )
}

/** Route-level code splitting: each page (and Recharts) loads only when visited. */
function page<M extends Record<string, unknown>>(load: () => Promise<M>, name: keyof M) {
  return async () => ({ Component: (await load())[name] as React.ComponentType })
}

export const routes: RouteObject[] = [
  {
    element: <AppLayout />,
    children: [
      { path: '/', lazy: page(() => import('@/pages/overview'), 'OverviewPage') },
      { path: '/news', lazy: page(() => import('@/pages/news'), 'NewsPage') },
      { path: '/articles/:id', lazy: page(() => import('@/pages/article'), 'ArticlePage') },
      { path: '/keywords', lazy: page(() => import('@/pages/keywords'), 'KeywordsPage') },
      { path: '/analytics', lazy: page(() => import('@/pages/analytics'), 'AnalyticsPage') },
      { path: '/reports', lazy: page(() => import('@/pages/reports'), 'ReportsPage') },
      { path: '/reports/:id', lazy: page(() => import('@/pages/reports'), 'ReportsPage') },
      { path: '/search', lazy: page(() => import('@/pages/search'), 'SearchPage') },
      { path: '/sources', lazy: page(() => import('@/pages/sources'), 'SourcesPage') },
      { path: '/logs', lazy: page(() => import('@/pages/logs'), 'LogsPage') },
      { path: '/logs/:id', lazy: page(() => import('@/pages/logs'), 'LogsPage') },
      { path: '*', element: <NotFound /> },
    ],
  },
]

const router = createBrowserRouter(routes)
const queryClient = makeQueryClient()

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <TooltipProvider delayDuration={200}>
        <RouterProvider router={router} />
      </TooltipProvider>
    </QueryClientProvider>
  )
}
