"""FastAPI service (architecture.md §7).

Run with:  uvicorn app.main:app
Tests build their own app with `create_app(settings, repo=..., ranker=...)`.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.config import Settings, get_settings
from app.data.repository import DataNotLoadedError, RestaurantRepository
from app.middleware import RequestContextMiddleware
from app.models import (
    BudgetOption,
    BudgetsResponse,
    CuisinesResponse,
    ErrorResponse,
    HealthResponse,
    ListingTypesResponse,
    LocationsResponse,
    NamedCount,
    RecommendationResponse,
    UserPreferences,
)
from app.services.llm_ranker import LLMRanker
from app.services.normalizer import InvalidPreferenceError
from app.services.recommender import Recommender
from app.utils.logging import configure_logging, get_request_id

log = logging.getLogger(__name__)

RETRY_AFTER_S = 30
_ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    422: {"model": ErrorResponse, "description": "Invalid input, with suggestions"},
    503: {"model": ErrorResponse, "description": "Restaurant data is not loaded"},
}
_HTTP_ERROR_CODES = {
    404: "not_found",
    405: "method_not_allowed",
    413: "body_too_large",
    415: "unsupported_media_type",
}


class DataUnavailable(Exception):
    """The restaurant data is not loaded, so nothing can be served (A-01)."""


def create_app(
    settings: Settings | None = None,
    repo: RestaurantRepository | None = None,
    ranker: LLMRanker | None = None,
    *,
    configure_logs: bool = True,
) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if configure_logs:
            configure_logging(settings.LOG_LEVEL)
        if app.state.repo is None:
            _load_data(app, settings, ranker)
        if not llm_enabled(settings):
            reason = "ENABLE_LLM is false" if not settings.ENABLE_LLM else "GROQ_API_KEY is not set"
            log.warning("LLM disabled (%s): serving template recommendations", reason)  # S-03
        yield

    app = FastAPI(
        title="Zomato Restaurant Recommender",
        version="0.1.0",
        description="Restaurant recommendations from Zomato data, ranked and explained by an LLM.",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.repo = None
    app.state.recommender = None
    app.state.load_error = None
    if repo is not None:
        _attach(app, repo, settings, ranker)

    # The last middleware added runs first. CORS goes outermost so that error
    # responses written by RequestContextMiddleware also carry CORS headers.
    app.add_middleware(RequestContextMiddleware, max_body_bytes=settings.MAX_BODY_BYTES)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
    )
    _add_error_handlers(app)
    _add_routes(app)
    return app


def llm_enabled(settings: Settings) -> bool:
    return settings.ENABLE_LLM and settings.GROQ_API_KEY is not None


def _load_data(app: FastAPI, settings: Settings, ranker: LLMRanker | None) -> None:
    try:
        repo = RestaurantRepository.load(settings.DATA_PATH, settings.META_PATH)
    except DataNotLoadedError as exc:
        # Keep running: /health reports it and other endpoints return 503.
        app.state.load_error = str(exc)
        log.error("restaurant data not loaded: %s", exc)
        return
    _attach(app, repo, settings, ranker)
    log.info("restaurant data loaded", extra={"fields": {"restaurants": len(repo)}})


def _attach(
    app: FastAPI, repo: RestaurantRepository, settings: Settings, ranker: LLMRanker | None
) -> None:
    app.state.repo = repo
    app.state.recommender = Recommender(repo, settings, ranker)


# --- Routes ---
def _add_routes(app: FastAPI) -> None:
    @app.post(
        "/recommendations",
        response_model=RecommendationResponse,
        responses=_ERROR_RESPONSES,
        tags=["recommendations"],
        summary="Recommend restaurants for a set of preferences",
    )
    def recommend(prefs: UserPreferences, request: Request) -> RecommendationResponse:
        # A plain `def`: FastAPI runs it in a thread pool, so the blocking LLM call
        # does not hold up other requests (L-19).
        recommender: Recommender | None = request.app.state.recommender
        if recommender is None:
            raise DataUnavailable
        return recommender.recommend(prefs)

    @app.get(
        "/meta/locations",
        response_model=LocationsResponse,
        responses={503: _ERROR_RESPONSES[503]},
        tags=["meta"],
        summary="Locations in the data, for the location picker",
    )
    def locations(request: Request) -> LocationsResponse:
        return LocationsResponse(locations=_named_counts(_repo(request).meta.get("locations")))

    @app.get(
        "/meta/cuisines",
        response_model=CuisinesResponse,
        responses={503: _ERROR_RESPONSES[503]},
        tags=["meta"],
        summary="Cuisines in the data, for the cuisine picker",
    )
    def cuisines(request: Request) -> CuisinesResponse:
        return CuisinesResponse(cuisines=_named_counts(_repo(request).meta.get("cuisines")))

    @app.get(
        "/meta/listing-types",
        response_model=ListingTypesResponse,
        responses={503: _ERROR_RESPONSES[503]},
        tags=["meta"],
        summary="Zomato listing types (Delivery, Dine-out, Buffet, ...), for the listing picker",
    )
    def listing_types(request: Request) -> ListingTypesResponse:
        entries = _repo(request).meta.get("listing_types")
        return ListingTypesResponse(listing_types=_named_counts(entries))

    @app.get(
        "/meta/budgets",
        response_model=BudgetsResponse,
        responses={503: _ERROR_RESPONSES[503]},
        tags=["meta"],
        summary="Budget tiers with their ₹-for-two ranges",
    )
    def budgets(request: Request) -> BudgetsResponse:
        low_max, medium_max = _repo(request).budget_thresholds
        return BudgetsResponse(
            budgets=[
                BudgetOption(value="low", min_cost=None, max_cost=low_max),
                BudgetOption(value="medium", min_cost=low_max + 1, max_cost=medium_max),
                BudgetOption(value="high", min_cost=medium_max + 1, max_cost=None),
            ]
        )

    @app.get("/health", response_model=HealthResponse, tags=["ops"], summary="Health check")
    def health(request: Request) -> JSONResponse:
        state = request.app.state
        repo: RestaurantRepository | None = state.repo
        settings: Settings = state.settings
        body = HealthResponse(
            status="ok" if repo is not None else "unavailable",
            data="ok" if repo is not None else "not_loaded",
            restaurants=len(repo) if repo is not None else 0,
            # The app serves template results without the LLM, so a disabled LLM
            # does not make it unhealthy (A-09).
            llm="enabled" if llm_enabled(settings) else "disabled",
            llm_model=settings.LLM_MODEL if llm_enabled(settings) else None,
        )
        return JSONResponse(body.model_dump(), status_code=200 if repo is not None else 503)


def _repo(request: Request) -> RestaurantRepository:
    repo: RestaurantRepository | None = request.app.state.repo
    if repo is None:
        raise DataUnavailable
    return repo


def _named_counts(entries: object) -> list[NamedCount]:
    """meta.json [{"name", "count"}] -> sorted, de-duplicated, no blank names (A-08)."""
    counts: dict[str, int] = {}
    for entry in entries if isinstance(entries, list) else []:
        name = str(entry.get("name") or "").strip() if isinstance(entry, dict) else ""
        if name:
            counts[name] = counts.get(name, 0) + int(entry.get("count") or 0)
    return [NamedCount(name=n, count=c) for n, c in sorted(counts.items(), key=_sort_key)]


def _sort_key(item: tuple[str, int]) -> tuple[str, str]:
    return item[0].casefold(), item[0]


# --- Errors: one JSON shape for every error, always with the request ID (A-07) ---
def _error(
    request: Request,
    status: int,
    error: str,
    message: str,
    headers: Mapping[str, str] | None = None,
    **extra: Any,
) -> JSONResponse:
    request_id = getattr(request.state, "request_id", None) or get_request_id() or ""
    body = {"error": error, "message": message, "request_id": request_id}
    body.update({k: v for k, v in extra.items() if v is not None})
    return JSONResponse(body, status_code=status, headers=headers)


def _add_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(InvalidPreferenceError)
    async def invalid_preference(request: Request, exc: InvalidPreferenceError) -> JSONResponse:
        return _error(
            request,
            422,
            "invalid_preference",
            exc.message,
            field=exc.field,
            suggestions=exc.suggestions,
        )

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
        details = [_validation_detail(e) for e in exc.errors()]
        return _error(request, 422, "invalid_request", "Some fields are invalid.", details=details)

    @app.exception_handler(DataUnavailable)
    async def data_unavailable(request: Request, exc: DataUnavailable) -> JSONResponse:
        return _error(
            request,
            503,
            "data_unavailable",
            "Restaurant data is not loaded yet. Please try again shortly.",
            headers={"Retry-After": str(RETRY_AFTER_S)},
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = _HTTP_ERROR_CODES.get(exc.status_code, f"http_{exc.status_code}")
        return _error(request, exc.status_code, code, str(exc.detail), headers=exc.headers)


def _validation_detail(error: Any) -> dict[str, str]:
    """A pydantic error -> {"field", "message"}. The submitted value is not echoed back."""
    message = str(error.get("msg", "Invalid value"))
    if error.get("type") == "json_invalid":  # loc is ("body", <char position>)
        return {"field": "body", "message": "Request body is not valid JSON."}
    loc = [str(part) for part in error.get("loc", ()) if part != "body"]
    return {"field": ".".join(loc) or "body", "message": message}


app = create_app()
