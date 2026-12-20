# Zomato Restaurant Recommender

An AI-powered restaurant recommendation service. It filters the Zomato dataset by your preferences (location, budget, cuisine, minimum rating, free-text notes) and uses an LLM on Groq (`openai/gpt-oss-120b`) to rank the matches and explain why each one fits.

- Problem statement: [docs/problemStatement.md](docs/problemStatement.md)
- Architecture: [docs/architecture.md](docs/architecture.md)
- Implementation plan: [docs/implementation-plan.md](docs/implementation-plan.md)
- Edge cases: [docs/edgecase.md](docs/edgecase.md)

> **Status:** Phases 0–5 (setup, data ingestion, retrieval, LLM recommendation engine, API, UI) are done. Usage instructions will be completed in Phase 7.

## Setup

Requires Python 3.11 or newer.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env        # optional: adjust settings
```

### Groq API key

Create a key at console.groq.com/keys and put it in `.env`:

```
GROQ_API_KEY=gsk_...
```

Without a key the app still runs, but recommendations use the template fallback instead of AI explanations.

The free Groq tier allows 8,000 tokens per minute. One recommendation uses about 5k tokens, so expect about one AI-ranked request every 30–40 s; requests beyond that get fallback results at once. Some corporate networks block `api.groq.com`; the app then logs `network_blocked` and falls back.

## Data

```bash
python scripts/ingest.py    # downloads zomato.csv (~575 MB) on first run, then builds
                            # data/processed/restaurants.parquet and meta.json
```

The dataset covers Bangalore only (93 localities).

## Try it

```bash
python scripts/try_recommend.py --pause 40    # 4 sample queries against the live LLM
python scripts/try_recommend.py --no-llm      # same queries, template fallback only
```

## Run the API

All commands below assume the virtual environment is active (`source .venv/bin/activate`, once per terminal). Without it you get `command not found: uvicorn`; run `.venv/bin/uvicorn ...` instead.

```bash
uvicorn app.main:app --reload --no-access-log   # http://127.0.0.1:8000/docs
```

```bash
curl -s -X POST http://127.0.0.1:8000/recommendations \
  -H 'content-type: application/json' \
  -d '{"location": "Indiranagar", "budget": "medium", "cuisines": ["italian"],
       "listing_types": ["Dine-out"], "min_rating": 4.0,
       "additional_preferences": "family dinner"}'
```

Other endpoints: `GET /meta/locations`, `GET /meta/cuisines`, `GET /meta/listing-types`, `GET /meta/budgets`, `GET /health`. The app logs its own access line per request (JSON, with the request ID), hence `--no-access-log`.

## Run the web app

The front end is a React app in `web/` (Vite, TypeScript, Tailwind CSS, GSAP). It needs Node 20 or newer. With the API running (previous section), in a second terminal:

```bash
cd web
npm install                 # first time only
npm run dev                 # opens http://localhost:5173
```

The dev server forwards `/api/*` to the API at `http://127.0.0.1:8000`. If the API runs elsewhere, set `API_PROXY_TARGET`, e.g. `API_PROXY_TARGET=http://127.0.0.1:8765 npm run dev`.

To build for production: `npm run build` writes static files to `web/dist/`. The built app calls `VITE_API_BASE_URL` (default `/api`, set at build time), so serve it behind the same origin as the API or add its origin to `CORS_ORIGINS`.

## Development

```bash
pytest                      # run API tests
ruff check .                # lint
mypy app scripts            # type-check

cd web
npm test                    # web app tests (Vitest)
npm run lint                # lint (oxlint)
npm run build               # type-check and production build
```

## Project layout

```
app/          application code (config, data, services, API)
scripts/      offline scripts (ingestion, manual checks)
web/          React front end (Vite, Tailwind, GSAP)
tests/        unit and integration tests
evals/        LLM evaluation cases and runner
data/         raw and processed data (not committed)
docs/         design documents
```
