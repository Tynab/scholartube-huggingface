# scholartube-huggingface

[![CI](https://github.com/Tynab/scholartube-huggingface/actions/workflows/ci.yml/badge.svg)](https://github.com/Tynab/scholartube-huggingface/actions/workflows/ci.yml)

ScholarTube Edu (Hugging Face edition) is an AI-powered course marketplace for academic YouTube lectures. Students enroll in courses, watch lessons, track progress, and generate AI study material (summary, key concepts, flashcards) from each lesson's transcript with Hugging Face Inference Providers.

## Repository layout

| Folder | Stack | Description |
| --- | --- | --- |
| [`scholartube-huggingface-fe`](scholartube-huggingface-fe) | Next.js 16, React 19, TypeScript | Web frontend |
| [`scholartube-huggingface-be`](scholartube-huggingface-be) | FastAPI, SQLAlchemy 2, Alembic, Hugging Face Hub | REST API, database, AI pipeline |

## Quick start

Requirements: Node.js 22.12+ and Python 3.11+.

1. Start the backend on port 8000:

   ```bash
   cd scholartube-huggingface-be
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   cp .env.example .env   # add HF_TOKEN for the AI features
   uvicorn app.main:app --reload --port 8000
   ```

2. Start the frontend on port 3000 in another terminal:

   ```bash
   cd scholartube-huggingface-fe
   npm install
   cp .env.example .env.local   # NEXT_PUBLIC_DEMO_MODE=true shows the demo accounts
   npm run dev
   ```

3. Open http://localhost:3000 and sign in with a demo account, for example `student@scholartube.edu` / `Demo@12345`.

Without a PostgreSQL configuration the backend uses a local SQLite file, applies migrations and, in development, seeds demo data on first start.

Both folders also have a `Dockerfile` (see each README).

## Checks

CI runs on every pull request and on `main`:

- Frontend: `npm run lint`, `npm run typecheck`, `npm test`, `npm run build`
- Backend: `ruff check .`, `pytest` on SQLite and PostgreSQL, and a dry run of the PostgreSQL migrations
- Docker: both images build and start healthy with production defaults

Run them locally from each folder before opening a pull request. See each folder's README for details.
