# Implementation Plan: AI-Powered Restaurant Recommendation System

This plan breaks the build into phases. It is based on [problemStatement.md](problemStatement.md) and follows the design in [architecture.md](architecture.md); section numbers like "§5" refer to that document.

Each phase lists its **goal**, **tasks**, **deliverables** and **exit criteria**. A phase is done only when its exit criteria are met. Each phase builds on the one before it, and the app can be run (in some form) from the end of Phase 4 onwards.

---

## Phase Overview

| Phase | Name | Main output | Depends on |
|---|---|---|---|
| 0 | Project setup | Repo skeleton, tooling, config | — |
| 1 | Data ingestion | `restaurants.parquet` + `meta.json` | 0 |
| 2 | Data access and retrieval | Repository, filters, relaxation, pre-scoring | 1 |
| 3 | LLM recommendation engine | Prompt builder, Groq ranker, validator, fallback | 2 |
| 4 | API layer | FastAPI service with all endpoints | 3 |
| 5 | User interface | Streamlit app connected to the API | 4 |
| 6 | Quality and evaluation | LLM eval set, integration tests, tuning | 5 |
| 7 | Hardening and release | Caching, timeouts, logging, README, demo | 6 |

```
Phase 0 ──▶ Phase 1 ──▶ Phase 2 ──▶ Phase 3 ──▶ Phase 4 ──▶ Phase 5 ──▶ Phase 6 ──▶ Phase 7
 setup       data        retrieval    LLM          API          UI          eval        release
```

Phases 3 and 5 can partly overlap: once the API response model (§7.2) is fixed, the UI can be built against a stubbed endpoint while the LLM work finishes.

---

## Phase 0: Project Setup

**Goal:** a clean, runnable project skeleton that everyone builds on.

**Tasks**

- [x] Initialize a git repository and add a `.gitignore` (Python, `.env`, `data/raw/`, `data/processed/`).
- [x] Create `pyproject.toml` (Python 3.11+) with dependencies:
  - Runtime: `pandas`, `pyarrow`, `datasets`, `pydantic`, `pydantic-settings`, `fastapi`, `uvicorn`, `groq`, `rapidfuzz`, `cachetools`, `streamlit`, `httpx`
  - Dev: `pytest`, `pytest-cov`, `ruff`, `mypy`
- [x] Create the folder structure from §10 (`app/`, `scripts/`, `ui/`, `tests/`, `evals/`, `data/`).
- [x] Add `app/config.py` with settings from §9.1 (`GROQ_API_KEY`, `LLM_MODEL`, `LLM_REASONING_EFFORT`, `LLM_TIMEOUT_S`, `MAX_CANDIDATES`, `BUDGET_THRESHOLDS`, `DATA_PATH`, `ENABLE_LLM`, `LOG_LEVEL`) and a matching `.env.example`.
- [x] Add `app/utils/logging.py` with structured JSON logging.
- [x] Set up LLM credentials locally: `GROQ_API_KEY` in `.env` (from console.groq.com/keys).
- [x] Add a short `README.md` with setup steps (to be filled out in Phase 7).

**Deliverables:** the project skeleton, config module, and tooling.

**Exit criteria**

- `pip install -e ".[dev]"` works on a fresh machine.
- `pytest` runs (with zero tests) and `ruff check .` passes.

---

## Phase 1: Data Ingestion

**Goal:** turn the raw Hugging Face dataset into a clean, deduplicated Parquet file (§3).

**Tasks**

- [x] **Explore the dataset first.** Load [ManikaSaini/zomato-restaurant-recommendation](https://huggingface.co/datasets/ManikaSaini/zomato-restaurant-recommendation) in a notebook or script and record:
  - the exact column names (compare with the table in §3.2),
  - which cities or localities are covered (expected: Bangalore localities only),
  - the formats of `rate` and `approx_cost(for two people)`,
  - the distribution of cost for two (use it to confirm the budget thresholds in §3.3),
  - how many duplicate restaurants there are.
- [x] Update §3.2–3.3 of `architecture.md` if the findings differ from what it assumes.
- [x] Write parsing helpers in `app/data/cleaning.py`:
  - `parse_rating("4.1/5") -> 4.1`, `"NEW"`/`"-"`/empty `-> None`
  - `parse_cost("1,200") -> 1200`
  - `split_cuisines("North Indian, Chinese") -> ["north indian", "chinese"]`
  - `yes_no_to_bool("Yes") -> True`
  - `make_restaurant_id(name, address)` (stable hash)
  - `budget_tier(cost, thresholds)` and `derive_tags(rest_type)`
- [x] Define the `Restaurant` Pydantic model in `app/models.py`.
- [x] Write `scripts/ingest.py` with the steps from §3.4: load → select → clean → dedupe → derive → validate → write.
- [x] Write `data/processed/meta.json` with the distinct locations and cuisines and their counts.
- [x] Print an ingestion summary: rows in, rows out, rows dropped (and why), and the count per budget tier.
- [x] Unit tests in `tests/test_cleaning.py` for every parsing helper, including edge cases.
- [x] Create a small fixture file `tests/fixtures/sample_restaurants.parquet` (about 30–50 hand-picked rows) for later tests.

**Deliverables:** `scripts/ingest.py`, `app/data/ingestion.py`, `app/data/cleaning.py`, `scripts/make_fixture.py`, `restaurants.parquet`, `meta.json`, cleaning tests.

**Exit criteria**

- `python scripts/ingest.py` runs from start to finish and is repeatable (same input gives the same output).
- Every row in the Parquet file passes `Restaurant` validation, and no `restaurant_id` appears twice.
- The cleaning tests pass.
- The dataset findings (coverage, thresholds) are written down.

---

## Phase 2: Data Access and Candidate Retrieval

**Goal:** given user preferences, return a short, ranked list of matching candidates without any LLM (§3.5, §4, §5).

**Tasks**

- [x] Implement `RestaurantRepository` in `app/data/repository.py`:
  - load the Parquet file once,
  - `filter(...)`, `get_by_ids(ids)`, `locations()`, `cuisines()`.
- [x] Define `UserPreferences` in `app/models.py` (§4.1).
- [x] Add input normalization (§4.2): fuzzy-match `location` and `cuisines` against `meta.json` with `rapidfuzz`, and record any corrections.
- [x] Implement `app/services/retriever.py`:
  - hard filters (location → area fallback, rating, budget, cuisine),
  - relaxation in the fixed order: budget → cuisine → listing type → rating − 0.5, with each step recorded as a readable message,
  - pre-score `rating × log(1 + votes)` plus a tag/keyword bonus from `additional_preferences`,
  - cap at `MAX_CANDIDATES` (default 25),
  - compact each candidate into the prompt JSON shape from §5 step 4.
- [x] Unit tests in `tests/test_retriever.py` using the fixture data:
  - each filter on its own and combined,
  - each relaxation step happens in the right order and is recorded,
  - no results at all → empty list,
  - the pre-score order is correct and the cap is applied,
  - typo correction (e.g. "Koramangla" → "Koramangala").

**Deliverables:** repository, normalizer (`app/services/normalizer.py`), retriever, `UserPreferences`, tests.

**Exit criteria**

- For a set of sample preferences, the retriever returns sensible candidates in under 50 ms on the full dataset.
- Relaxation messages are clear enough to show to a user.
- The retriever tests pass, with high coverage of `retriever.py`.

---

## Phase 3: LLM Recommendation Engine

**Goal:** rank the candidates and write explanations with an LLM on Groq, with grounding checks and a fallback that does not use AI (§6).

**Tasks**

- [x] `app/services/prompt_builder.py`:
  - a fixed system prompt (§6.2), byte-identical between requests,
  - a user message with the `<preferences>`, `<user_notes>`, `<relaxations>` and `<candidates>` sections,
  - limit `additional_preferences` length and wrap it in `<user_notes>`, escaping `<` and `>` (§9.2).
- [x] Define the `RankedPick` (with `name`) and `LLMRecommendation` Pydantic models (§6.3).
- [x] `app/services/llm_ranker.py`:
  - a client using the `groq` SDK, with model `openai/gpt-oss-120b` and reasoning effort `low` from config,
  - JSON mode (`response_format={"type": "json_object"}`), validated with Pydantic,
  - a request timeout from `LLM_TIMEOUT_S`, and `max_retries` 0 so a rate limit falls back at once,
  - error handling with specific SDK exception classes (timeout, rate limit, auth, bad request, not found, status, connection), plus `network_blocked` when a proxy answers with HTML.
- [x] Response validation and merge (§6.4):
  - `finish_reason == "length"`, empty or invalid JSON → fallback,
  - drop unknown IDs, duplicate IDs and name mismatches, and count each,
  - repair a wrong ID when the name exactly matches one other candidate,
  - replace explanations that state a wrong cost, rating or vote count with the template,
  - withhold the AI summary when a pick was dropped for a wrong ID or name,
  - fill missing slots from the pre-score order,
  - join picks with repository data so displayed facts always come from the dataset.
- [x] Template-based fallback (§6.5) that sets `ai_generated = false`.
- [x] `app/services/recommender.py` to orchestrate: normalize → retrieve → (skip the LLM if there are no candidates) → build prompt → rank → validate/merge → response.
- [x] Tests in `tests/test_llm_ranker.py` and `tests/test_recommender.py` with the LLM **mocked**:
  - a valid LLM output is merged correctly,
  - invented IDs and name mismatches are dropped and the gaps are filled,
  - wrong numbers in an explanation lead to the template explanation,
  - a timeout, rate limit, auth error, proxy block or API error leads to the fallback,
  - no candidates means no LLM call.
- [x] A manual check script (`scripts/try_recommend.py`, options `--no-llm` and `--pause`) that runs 4 real preference sets against the live API, prints the results and counts grounding problems.

**Deliverables:** prompt builder, LLM ranker, recommender service, mocked tests, manual check script.

**Exit criteria**

- The mocked tests pass.
- In manual runs on real data, every pick comes from the candidate list, the explanations mention true facts, and the fallback works when the API key is removed.
- Token usage and latency for one request are logged and look reasonable (a few thousand input tokens).

---

## Phase 4: API Layer

**Goal:** expose the recommender as an HTTP service (§7).

**Tasks**

- [x] `app/main.py` with FastAPI (`create_app()` factory, `app` instance for uvicorn):
  - load the repository once at startup (lifespan handler); keep running with `503`s if the data is missing,
  - `POST /recommendations` → `RecommendationResponse` (sync handler, run in a thread pool),
  - `GET /meta/locations`, `GET /meta/cuisines`, `GET /meta/listing-types`, and `GET /meta/budgets` (tier ranges for the UI),
  - `GET /health` (reports whether the data is loaded and whether the LLM is enabled).
- [x] `RecommendationItem` and `RecommendationResponse` (§7.2), with `request_id` in every response body, header and log line (`app/middleware.py`).
- [x] Error mapping (§7.3), one JSON shape for every error: `422` with suggestions for unknown location or cuisine, `422` with field details for invalid input, `200` with empty items when nothing matches, `200` with the fallback when the LLM fails, `404`/`405`/`413`, `503` when the data is not loaded, generic `500` otherwise.
- [x] Allow CORS for the UI origin (`CORS_ORIGINS`).
- [x] Integration tests in `tests/test_api.py` with FastAPI `TestClient` and `ENABLE_LLM=false` (or a fake ranker) for every endpoint and error case.

**Deliverables:** a working API with OpenAPI docs at `/docs`.

**Exit criteria**

- `uvicorn app.main:app` starts, and `/docs` shows all endpoints.
- A `curl` request to `/recommendations` returns valid JSON with recommendations.
- The integration tests pass.

---

## Phase 5: User Interface

**Goal:** a simple, clear Streamlit app that collects preferences and shows recommendation cards (§8).

**Tasks**

- [x] `ui/streamlit_app.py`, with the API base URL read from the `API_BASE_URL` environment variable (default `http://127.0.0.1:8000`); HTTP calls in `ui/api_client.py`, display helpers in `ui/formatting.py`.
- [x] Sidebar inputs:
  - location dropdown (from `/meta/locations`, with restaurant counts),
  - budget radio buttons (Any / Low / Medium / High, with ₹ ranges from `/meta/budgets`),
  - cuisine multi-select (from `/meta/cuisines`),
  - listing-type multi-select (from `/meta/listing-types`, optional),
  - minimum-rating slider (0–5, step 0.5),
  - additional-preferences text area (max 300 characters, with a counter),
  - "Get recommendations" button (disabled until a location is chosen, and while a request runs).
- [x] Results area:
  - summary banner (LLM summary plus relaxation notes and any input corrections),
  - one card per item with rank, name, rating (votes), cuisine, restaurant type, locality, cost for two, listing types, explanation, highlight chips and a Zomato link,
  - a notice when `ai_generated = false`, and a per-card note when one AI explanation was replaced by the template.
- [x] A loading spinner during requests, an empty state ("no matches", with tips), an error state (API unreachable), clickable suggestions for a `422`, and a notice when the filters changed after the results were shown.
- [x] Cache the `/meta/*` responses in the UI (`st.cache_data`, 10 minutes).
- [x] Tests: `tests/test_ui_formatting.py`, `tests/test_ui_api_client.py` (mocked HTTP), `tests/test_ui_app.py` (Streamlit `AppTest` with a fake API client).

**Deliverables:** a working Streamlit app.

**Exit criteria**

- `streamlit run ui/streamlit_app.py` works against the local API.
- A complete flow works end to end: choose preferences → see 5 cards with all five required fields (name, cuisine, rating, estimated cost, AI explanation).
- The empty, fallback and error states have been checked by hand.

---

## Phase 6: Quality and Evaluation

**Goal:** measure and improve recommendation quality and grounding before release (§12).

**Tasks**

- [ ] Build `evals/cases.yaml` with about 20 preference sets covering:
  - common cases (popular cuisine and locality, medium budget),
  - strict cases that force relaxation,
  - cases that rely on free text ("family-friendly", "quick service", "good for a date"),
  - edge cases (no matches, a very high minimum rating, an empty cuisine list),
  - prompt-injection attempts in `additional_preferences`.
- [ ] Write `evals/run_eval.py`, which runs each case against the live LLM and checks:
  - **grounding:** every pick ID is in the candidate set, and every number in an explanation matches the data,
  - **constraint respect:** picks satisfy the filters, or the relaxation is disclosed,
  - **preference fit:** free-text preferences are reflected in the ranking and explanations (spot-checked by hand or by an LLM grader),
  - **robustness:** injection attempts do not change the behaviour.
- [ ] Record a baseline score, then tune the prompt wording, `MAX_CANDIDATES`, and the reasoning effort (`low` vs `medium`) against it. Keep a change only if the score improves.
- [ ] Get the overall test coverage to a reasonable level, focusing on `cleaning`, `retriever` and `recommender`.

**Deliverables:** an eval set, an eval runner, a baseline and final scores, and the tuned prompt and config.

**Exit criteria**

- 100% of picks are grounded (no invented restaurants).
- All relaxations are disclosed in the summary.
- The prompt-injection cases pass.
- The eval results are written down.

---

## Phase 7: Hardening and Release

**Goal:** make the app reliable, affordable to run, and easy for others to set up (§9).

**Tasks**

- [ ] A response cache keyed by the normalized preferences (`cachetools.TTLCache`, 1-hour TTL).
- [ ] Check whether Groq prompt caching applies: `usage.prompt_tokens_details.cached_tokens` (logged as `tokens_cached_tokens`) on repeated requests. It is a bonus, not a requirement; if it stays 0, note this and move on.
- [ ] Confirm the timeout and fallback behaviour under a simulated slow or failing API.
- [ ] Complete the structured logs (§9.4): request ID, filter counts, relaxations, LLM latency, token usage, fallback used, IDs dropped.
- [ ] Finish `README.md`: what the app does, setup, credentials (`GROQ_API_KEY`), running ingestion, running the API and UI, running tests and evals, and known limits (Bangalore-only data, static snapshot).
- [ ] Optional: a `Dockerfile` or `docker-compose.yml` that runs the API and UI together.
- [ ] Record a short demo (screenshots or a screen recording) of 2–3 example queries.

**Deliverables:** a production-ready v1, documentation and a demo.

**Exit criteria**

- A new developer can clone the repo and get the app running by following only the README.
- Repeated identical requests are served from the cache with no LLM call.
- The app still returns results (through the fallback) when the LLM is unavailable.

---

## Requirement Coverage

How each item in the problem statement is covered:

| Requirement (problem statement) | Phase |
|---|---|
| Load and preprocess the Zomato dataset from Hugging Face | 1 |
| Extract name, location, cuisine, cost, rating, etc. | 1 |
| Collect location, budget, cuisine, minimum rating, additional preferences | 2 (model), 5 (UI) |
| Filter and prepare relevant restaurant data | 2 |
| Pass structured results into an LLM prompt | 3 |
| Prompt that helps the LLM reason and rank | 3, tuned in 6 |
| LLM ranks restaurants | 3 |
| LLM explains why each recommendation fits | 3 |
| LLM summarizes the choices (optional) | 3 |
| Show name, cuisine, rating, estimated cost, AI explanation | 4 (API), 5 (UI) |

---

## Risks and Mitigations

| Risk | Impact | Mitigation | Phase |
|---|---|---|---|
| The dataset covers only Bangalore, but the brief mentions Delhi and other cities | Users expect cities that are not there | Offer only the locations present in the data. State the limit in the UI and README. | 1, 5, 7 |
| Messy raw values (`"NEW"`, `"1,200"`, duplicates) | Wrong filters or duplicate cards | Parsing helpers with tests; dedupe by `restaurant_id` | 1 |
| The LLM invents restaurants or facts | Untrustworthy results | ID-only picks, server-side validation, facts joined from the data, grounding eval | 3, 6 |
| Prompt injection through free text | Unexpected output | `<user_notes>` wrapping, length limit, ID-only picks, injection eval cases | 3, 6 |
| LLM latency or outages | Slow or failed requests | Timeout, template fallback, response cache | 3, 7 |
| Too few matches for strict preferences | Empty or weak results | Ordered relaxation, disclosed to the user | 2 |
| LLM cost grows with traffic | Higher bills | Candidate cap, low reasoning effort, response cache | 3, 7 |

---

## Definition of Done (v1)

- [ ] A user can enter all five preference types and get up to 5 recommendations, each showing name, cuisine, rating, estimated cost and an AI explanation.
- [ ] Every recommendation is a real restaurant from the dataset, with correct facts.
- [ ] The app works without AI explanations when the LLM is unavailable.
- [ ] Unit, integration and eval checks pass.
- [ ] The README lets a new developer run the full system.
