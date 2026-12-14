# HumanScriptAI — Frontend

Next.js 15 (App Router, TypeScript strict) UI for HumanScriptAI: research projects, literature discovery,
reference verification, an AI-assisted writing workspace (TipTap), quality review and exports.

Stack: Tailwind CSS, Radix/shadcn-style components, TipTap 2, TanStack Query 5, Zustand, React Hook Form + Zod.

## Development

```bash
cp .env.example .env.local
npm ci
# backend on :8010 (see ../backend), then:
npm run dev            # http://localhost:3000 — /api/v1/* is proxied to API_PROXY_TARGET
```

## Scripts

| Command | Purpose |
| --- | --- |
| `npm run build` | Production build (`output: "standalone"`) |
| `npm run lint` | ESLint (next/core-web-vitals + typescript) |
| `npm run typecheck` | `tsc --noEmit` |
| `npm test` | Vitest + Testing Library (jsdom) |
| `npm run e2e` | Playwright smoke test against `E2E_BASE_URL` (`npx playwright install chromium` first) |

## Layout

- `src/app` — routes: `(auth)` login/register, `(app)` dashboard, projects, `projects/[id]/{literature,references,write,review,export}`, settings
- `src/lib/api-client.ts` — fetch wrapper, bearer auth, single-flight token refresh, `ApiError`
- `src/lib/api/*` — typed endpoints + TanStack Query hooks (`query-keys.ts` factory)
- `src/lib/sse.ts` — SSE parser for the POST streaming AI endpoint
- `src/components/editor` — TipTap extensions (citation atom node preserving `data-cite` spans, placeholder highlighting)
- `src/components/write` — writing workspace (autosave with optimistic concurrency, AI assistant, refiner, quality, citations)

## Integrity

AI output is never saved without explicit author acceptance; every accept/reject is logged for the AI
transparency report. The Refiner improves clarity/concision only — there is no detector-evasion feature,
references are only ever shown from verified sources, and literature gaps are labelled as hypotheses.

## Docker

`docker build --build-arg NEXT_PUBLIC_API_URL=/api/v1 -t humanscriptai-web .` — runs the standalone server as a
non-root user on port 3000. In `docker-compose.yml`, nginx routes `/api/` to the API and `/` to this container.
