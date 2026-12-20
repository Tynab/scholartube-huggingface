# scholartube-huggingface-be

FastAPI backend for ScholarTube Edu, Hugging Face edition: authentication, course marketplace, lesson progress, YouTube transcripts (with language priority and translation) and AI study material (summary, key concepts, flashcards, quiz, outline) generated through Hugging Face Inference Providers.

## Run

Requires Python 3.11 or newer.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # add HF_TOKEN for the AI features
uvicorn app.main:app --reload --port 8000
```

API docs: http://localhost:8000/docs

Migrations run on startup. In local environments demo users and courses are seeded too (password `Demo@12345`, accounts listed in [`database/README.md`](database/README.md)).

### Docker

```bash
docker build --target runtime -t scholartube-huggingface-be .
docker run --rm -p 8000:8000 --env-file .env scholartube-huggingface-be

docker build --target test -t scholartube-huggingface-be:test . && docker run --rm scholartube-huggingface-be:test
```

The entrypoint waits for the database, then starts the API, which applies migrations.

## Configuration

See [`.env.example`](.env.example) for every setting. The main ones:

| Variable | Default | Notes |
| --- | --- | --- |
| `ENVIRONMENT` | `development` | Any value other than `development`, `dev`, `local` or `test` requires a strong `SECRET_KEY` and turns demo data off. |
| `SECRET_KEY` | placeholder | Signs access tokens. Use 32+ random characters outside development. |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `1440` | Token lifetime. `POST /api/auth/logout` revokes all of a user's tokens. |
| `SEED_DEMO_DATA` | on locally, off elsewhere | Demo accounts share the public password `Demo@12345`. |
| `DB_AUTO_MIGRATE` | `true` | Apply Alembic migrations on startup. |
| `BACKEND_CORS_ORIGINS` | `http://localhost:3000,http://127.0.0.1:3000` | Comma-separated frontend origins. |
| `LOGIN_MAX_ATTEMPTS`, `LOGIN_WINDOW_MINUTES` | `10`, `15` | Failed sign-ins allowed per email and IP. |
| `AI_REQUESTS_PER_HOUR` | `30` | AI generations per user per hour (admins are exempt). |
| `HF_TOKEN` | empty | Hugging Face access token. Server side only; never expose it to the frontend. |
| `HF_MODEL`, `HF_ALLOWED_MODELS` | `Qwen/Qwen2.5-7B-Instruct`, empty | Clients may only use the default model plus the allowed list. |
| `HF_INFERENCE_PROVIDER` | `auto` | Hugging Face routing (`auto` or a provider name). |
| `HF_MAX_TOKENS`, `HF_TIMEOUT_SECONDS` | `1200`, `120` | Per-call limits. |
| `HF_MAX_MAP_CALLS`, `HF_REDUCE_BATCH_SIZE`, `HF_MAX_CONCURRENCY` | `24`, `8`, `4` | Bound the map-reduce work for long videos (see below). |
| `YOUTUBE_PROXY_URL` | empty | Proxy for transcript requests; YouTube often blocks cloud server IPs. |
| `DATABASE_URL` / `DB_*` / `SQLITE_PATH` | SQLite file | PostgreSQL when `DATABASE_URL` or `DB_HOST`, `DB_USER`, `DB_PASSWORD`, `DB_DATABASE` are set. |

## How the AI pipeline works

Summaries and study artifacts use hierarchical map-reduce, so the whole video is covered:

1. **Map:** every non-empty transcript chunk is condensed. Long transcripts are merged into at most `HF_MAX_MAP_CALLS` groups of consecutive chunks, so a 6-hour lecture costs about as many calls as a 45-minute one. Up to `HF_MAX_CONCURRENCY` calls run in parallel.
2. **Reduce:** intermediate notes are merged `HF_REDUCE_BATCH_SIZE` at a time until they fit in one prompt.
3. **Final:** one call writes the summary, or the study artifact as JSON. Artifact items are checked against a schema (for example a flashcard needs `front` and `back`) and keep their `source_chunk` and `source_time`.

Transcript requests accept `preferred_languages` (track order, default `["vi", "en"]`) and optional `translate_to` (`vi` or `en`), which asks YouTube to translate the subtitles.

## Access rules

- Self-registration creates a **student**. Admins change roles with `POST /api/admin/users/{id}/role`.
- A lesson's video, study material and AI tools are open to enrolled students, the course instructor and admins. Preview lessons are open to every signed-in user.
- Enrollment is free; connect a payment provider in `create_enrollment` before charging for courses.
- Transcript, video and free-form AI endpoints are for instructors and admins.

## API overview

All routes are under `/api`. Everything except `/health`, `/auth/register` and `/auth/login` needs an `Authorization: Bearer <token>` header.

- `GET /health`, `GET /system/status`
- `POST /auth/register`, `POST /auth/login`, `POST /auth/logout`, `GET /auth/me`
- `GET /admin/users`, `POST /admin/users/{id}/role` (admin)
- `GET /marketplace/courses?limit=&offset=&q=&category=`, `GET /marketplace/courses/{id}`
- `POST /marketplace/enrollments`, `POST /marketplace/progress`
- `GET /marketplace/lessons/{id}/study-state?language=vi`
- `POST /marketplace/lessons/{id}/summary`, `POST /marketplace/lessons/{id}/artifacts`
- `GET /videos`, `GET /videos/{id}`, `POST /transcripts`, `POST /summaries`, `POST /study-artifacts` (instructor, admin)

AI errors: `400` `HF_TOKEN` not configured, `422` model not allowed or transcript unavailable, `429` hourly limit reached, `502` Hugging Face failure or invalid AI output.

## Development

```bash
pip install -r requirements-dev.txt
ruff check .
pytest
```

Tests use a temporary SQLite database (CI also runs them on PostgreSQL through `TEST_DATABASE_URL`) and never call Hugging Face or YouTube.

## Database

Migrations live in `migrations/` (Alembic). See [`database/README.md`](database/README.md) for upgrading, adding migrations and loading demo data.
