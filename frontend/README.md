# NewsPulse AI frontend

Vite + React 19 + TypeScript SPA. See the [root README](../README.md).

```bash
pnpm install
VITE_API_URL=http://localhost:8000 pnpm dev
pnpm lint && pnpm typecheck && pnpm test && pnpm build
BASE_URL=http://localhost:5173 pnpm e2e    # Playwright + axe, desktop and mobile
```
