import type { LucideIcon } from 'lucide-react'
import type { ReactNode } from 'react'

import { Card, CardAction, CardDescription, CardFooter, CardHeader, CardTitle } from '@/components/ui/card'

/** A headline figure in the style of shadcn's dashboard section cards. */
export function StatTile({ label, value, hint, icon: Icon }: { label: string; value: ReactNode; hint?: ReactNode; icon: LucideIcon }) {
  return (
    <Card className="@container/card gap-3 bg-gradient-to-t from-primary/5 to-card py-5 shadow-xs">
      <CardHeader className="px-5">
        <CardDescription>{label}</CardDescription>
        <CardTitle className="text-2xl font-semibold tabular-nums @[220px]/card:text-3xl">{value}</CardTitle>
        <CardAction>
          <span className="flex size-8 items-center justify-center rounded-lg bg-primary/10 text-primary">
            <Icon className="size-4" aria-hidden="true" />
          </span>
        </CardAction>
      </CardHeader>
      {hint && <CardFooter className="px-5 text-sm text-muted-foreground">{hint}</CardFooter>}
    </Card>
  )
}
