# SMSF Audit Assistant: web UI

The Next.js front end for the SMSF Audit Assistant, and its only UI (the Streamlit
prototype was retired). It listens on 127.0.0.1 only. All audit logic stays in the FastAPI service: this app only displays results
and sends the auditor's actions to the API.

## Run it

Start the API first, from the project root:

```bash
uvicorn smsf_auditor.api.main:app --reload
```

Then, in this folder:

```bash
npm install
```

```bash
npm run dev
```

Open <http://localhost:3000>. On the Mac, `scripts/mac/start.sh` builds and serves the
production version instead (see `docs/MAC_SETUP.md`).

The browser calls `/api/*` on this app, and Next.js passes those requests to the API at
`API_URL` (default `http://127.0.0.1:8000`; see `next.config.ts`). The API therefore never
has to be reachable from the network, and there are no cross-origin requests. Long
requests, such as a test run with AI explanations, are allowed up to 10 minutes.

## Scripts

| Command | What it does |
|---|---|
| `npm run dev` | Development server with hot reload. |
| `npm run build` then `npm start` | Production build and server. |
| `npm run lint` | ESLint. |
| `npm run typecheck` | TypeScript, no output. |
| `npm run gen:api` | Regenerates `src/lib/api/schema.ts` from the FastAPI schema. Run it after changing the API's request or response models, and commit the result: CI fails if it is out of date. Needs the project's Python environment. |

## Layout

```
src/app/                      pages (App Router)
  engagements/                funds and engagements, new fund, new audit
  audits/[auditId]/           dashboard, engagement, documents, financial (Part A),
                              compliance (Part B), anomalies, findings, reports, trail
  knowledge/                  knowledge base search and upload
src/components/               shell (sidebar, top bar), shared UI, charts, evidence lists
src/lib/api/                  typed client (openapi-fetch) and the generated schema
src/lib/hooks.ts              TanStack Query hooks: one per API call
src/lib/theme.ts, format.ts   colours, labels and en-AU number and date formats
```

## Rules this UI keeps

* Results are labelled *exception*, *insufficient evidence*, *no exception identified*
  or *not applicable*. Nothing in the UI says a fund "complied".
* Audit opinions are chosen only by the approved auditor on the sign-off form. The UI
  does not suggest or pre-select one.
* AI explanations are marked as AI-generated or template, with a reminder to verify them.
* Once an engagement is signed off, its forms are locked.
* No external fonts, scripts or analytics: the app works offline. The Mac scripts set
  `NEXT_TELEMETRY_DISABLED=1`.
* The "Signed in as" name is sent as the `X-User` header for the audit trail. It is not
  a login. Logins and roles come before any client data (roadmap Phase 4).
