# Retail Intelligence Platform — Web Console

React 19 + TypeScript front end for the existing Retail Intelligence Platform. It
consumes **only** the platform's existing REST APIs — there are no backend changes.

## Tech stack

React 19 · TypeScript (strict) · Vite 6 · React Router 7 · TanStack Query 5 ·
React Hook Form · Zod · Tailwind CSS 4 · shadcn/ui-style primitives (Radix) ·
Recharts · Leaflet / react-leaflet · Vitest + React Testing Library · Playwright · ESLint 9.

## Backend topology

The backend is composed of independent ASGI apps, each potentially on its own
port. The console talks to them through per-service base URLs (configurable):

| Service   | Default dev URL         | Endpoints                                                        | Auth        |
| --------- | ----------------------- | --------------------------------------------------------------- | ----------- |
| identity  | `http://localhost:8001` | `/auth`, `/users`, `/organizations`, `/projects`                | JWT bearer  |
| platform  | `http://localhost:8000` | `/health`, `/dashboard`, `/analytics/*`, `/business`, `/recommendations`, `/system` | none (GET)  |
| cameras   | `http://localhost:8002` | `/cameras/*`                                                    | JWT bearer  |
| zones     | `http://localhost:8003` | `/zones/*`                                                      | JWT bearer  |
| processing| `http://localhost:8003` | `/processing/*`                                                 | JWT bearer  |
| runtime   | `http://localhost:8004` | `/runtime/*`                                                    | JWT bearer  |

Copy `.env.example` to `.env` and adjust the `VITE_*_URL` values for your
deployment (they can all point at a single gateway if you front the services).

## Getting started

```bash
npm install
cp .env.example .env   # then edit URLs if needed
npm run dev            # http://localhost:5173
```

## Scripts

| Command                 | Description                              |
| ----------------------- | ---------------------------------------- |
| `npm run dev`           | Start the Vite dev server                |
| `npm run build`         | Typecheck + production build             |
| `npm run preview`       | Preview the production build             |
| `npm run lint`          | ESLint                                   |
| `npm run typecheck`     | TypeScript project references check      |
| `npm run test`          | Unit tests (Vitest, run once)            |
| `npm run test:watch`    | Unit tests in watch mode                 |
| `npm run test:coverage` | Unit tests with V8 coverage              |
| `npm run test:e2e`      | Playwright end-to-end tests              |

## Authentication

- Login (`POST /auth/login`) returns `access_token` + `refresh_token` + `expires_in`.
- Access tokens are sent as `Authorization: Bearer …`.
- On a `401`, the API client transparently refreshes once (single-flight) via
  `POST /auth/refresh` and retries; a failed refresh clears the session.
- Tokens live in `localStorage`; `is_super_admin` gates platform-wide actions
  (e.g. runtime lifecycle). Scoped org/project roles are resolved per resource.

## Structure

```
src/
  components/    ui primitives, layout, charts, theme, shared "common" pieces
  features/      auth, platform, cameras, zones (+ editor), processing, runtime,
                 organizations, projects — each with its API + query hooks
  pages/         one file per route
  lib/           api client, config, utils, query client
  types/         API contract types
  test/          Vitest setup
e2e/             Playwright specs
```
