# scholartube-huggingface-fe

Next.js (App Router) + TypeScript frontend for ScholarTube Edu, Hugging Face edition: course catalog, YouTube lesson player, progress tracking and the AI study panel.

## Requirements

- Node.js 22.12 or newer (see `.nvmrc`)
- The backend in [`../scholartube-huggingface-be`](../scholartube-huggingface-be) running (default `http://localhost:8000/api`)

## Run

```bash
npm install
cp .env.example .env.local
npm run dev
```

Open http://localhost:3000.

### Docker

```bash
docker build -t scholartube-huggingface-fe \
  --build-arg NEXT_PUBLIC_API_BASE_URL=http://localhost:8000/api .
docker run --rm -p 3000:3000 scholartube-huggingface-fe
```

`NEXT_PUBLIC_*` values are embedded at build time, so pass them as build arguments.

## Configuration

| Variable | Default | Description |
| --- | --- | --- |
| `NEXT_PUBLIC_API_BASE_URL` | `http://localhost:8000/api` | Backend API base URL. It is embedded at build time. |
| `NEXT_PUBLIC_DEMO_MODE` | off | `true` shows and prefills the demo accounts on the login screen. Keep it off in production. |

The backend must allow the frontend origin in `BACKEND_CORS_ORIGINS`.

## Scripts

| Command | What it does |
| --- | --- |
| `npm run dev` | Development server |
| `npm run build` | Production build (standalone output for Docker) |
| `npm start` | Serve the production build locally (the Docker image runs the standalone `server.js` instead) |
| `npm run lint` | ESLint (Next.js core web vitals + TypeScript rules) |
| `npm run typecheck` | TypeScript check without emitting files |
| `npm test` | Unit tests (Vitest) for the API client and helpers |

## Structure

```text
src/
  app/page.tsx          state, data loading and actions for the single-page app
  components/           AuthScreen, CatalogPanel, LearningPanel, AiPanel, AdminPanel, LessonPlayer, ui
  hooks/                useDebouncedValue
  lib/api.ts            typed API client and error handling
  lib/course.ts         lesson selection helpers
  lib/artifacts.ts      study material rendering helpers
  lib/transcript.ts     subtitle language priority and translation options
  lib/session.ts        token storage and the ?course=&lesson= address bar state
  types/api.ts          API response and payload types
```

The AI panel lets the learner choose the language of the study material, which subtitle track to try first (Vietnamese or English) and whether to translate subtitles first. A generation can be cancelled, and its result only appears if its lesson is still open. The AI buttons stay off while Hugging Face is not configured. Admins get a small user list to change roles.

The app sends a Content-Security-Policy (only its API and YouTube are allowed) and, in production builds, HSTS.

The open course and lesson are kept in the address bar (`?course=…&lesson=…`), so a lesson can be linked or reloaded. Locked lessons (not enrolled, not a preview) show a lock and no video.

The session token is kept in `localStorage` under `scholartube_edu_token`. Logout revokes every token of the user on the server (all devices). Any request that comes back `401` signs the user out, and other open tabs follow a sign-in or sign-out.
