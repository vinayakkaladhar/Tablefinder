"""API integration tests with FastAPI's TestClient. IDs refer to docs/edgecase.md.

The LLM is never called: tests use ENABLE_LLM=false or a fake ranker.
"""

import logging

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import _named_counts, create_app
from app.models import LLMRecommendation, RankedPick
from app.services.llm_ranker import RankerOutcome
from tests.conftest import FIXTURE, make_repo, restaurant

UI_ORIGIN = "http://localhost:5173"


class FakeRanker:
    def __init__(self, outcome=None, error=None):
        self.outcome = outcome or RankerOutcome(failure="timeout")
        self.error = error
        self.calls = 0

    def rank(self, message):
        self.calls += 1
        if self.error:
            raise self.error
        return self.outcome


def settings(**overrides):
    values = {"ENABLE_LLM": False, "GROQ_API_KEY": None, **overrides}
    return Settings(_env_file=None, **values)  # type: ignore[call-arg]


def client_for(repo=None, ranker=None, **overrides):
    app = create_app(settings(**overrides), repo=repo, ranker=ranker, configure_logs=False)
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def client(fixture_repo):
    with client_for(fixture_repo) as c:
        yield c


def post(client, body, **kwargs):
    return client.post("/recommendations", json=body, **kwargs)


# --- /recommendations ---
def test_recommendations_fallback_without_llm(client):  # S-06
    r = post(client, {"location": "Indiranagar", "top_k": 3})
    assert r.status_code == 200
    body = r.json()
    assert len(body["items"]) == 3 and body["ai_generated"] is False
    assert [i["rank"] for i in body["items"]] == [1, 2, 3]
    assert body["location"] == "Indiranagar"
    assert body["request_id"] == r.headers["x-request-id"]  # A-07


def test_recommendations_with_llm(fixture_repo):
    # Pick real candidates from a first, no-LLM request, then have the "LLM" reverse them.
    with client_for(fixture_repo) as plain:
        first = post(plain, {"location": "Indiranagar", "top_k": 2}).json()["items"]
    picks = [
        RankedPick(
            restaurant_id=i["restaurant_id"],
            name=i["name"],
            rank=n,
            explanation="Lovely.",
            fit_highlights=["Nice"],
        )
        for n, i in enumerate(reversed(first), 1)
    ]
    ranker = FakeRanker(
        RankerOutcome(recommendation=LLMRecommendation(picks=picks, summary="Both good."))
    )
    with client_for(fixture_repo, ranker, ENABLE_LLM=True, GROQ_API_KEY="gsk_test") as c:
        body = post(c, {"location": "Indiranagar", "top_k": 2}).json()
    assert ranker.calls == 1 and body["ai_generated"] is True
    assert [i["name"] for i in body["items"]] == [i["name"] for i in reversed(first)]
    assert body["summary"] == "Both good." and body["items"][0]["explanation"] == "Lovely."


def test_llm_failure_returns_fallback(fixture_repo):  # §7.3
    ranker = FakeRanker(RankerOutcome(failure="rate_limited"))
    with client_for(fixture_repo, ranker, ENABLE_LLM=True, GROQ_API_KEY="gsk_test") as c:
        r = post(c, {"location": "BTM"})
    assert r.status_code == 200 and r.json()["ai_generated"] is False and r.json()["items"]


def test_no_matches_same_schema():  # A-12
    repo = make_repo([restaurant(rating=3.0), restaurant(rating=3.1)])
    with client_for(repo) as c:
        r = post(c, {"location": "Indiranagar", "min_rating": 5})
    body = r.json()
    assert r.status_code == 200 and body["items"] == [] and body["summary"]
    assert body["ai_generated"] is False and body["candidates_considered"] == 0


def test_typo_corrected_with_note(client):
    body = post(client, {"location": "Indiranagr"}).json()
    assert body["location"] == "Indiranagar" and any("Indiranagr" in n for n in body["notes"])


def test_utf8_rupee_sign(client):  # A-13
    r = post(client, {"location": "Indiranagar", "top_k": 1})
    assert "application/json" in r.headers["content-type"]
    assert "₹".encode() in r.content  # not escaped as \\u20b9


# --- 422s ---
def test_unknown_location_has_suggestions(client):
    r = post(client, {"location": "Delhi"})
    body = r.json()
    assert r.status_code == 422 and body["error"] == "invalid_preference"
    assert body["field"] == "location" and body["suggestions"] and "Bangalore" in body["message"]
    assert body["request_id"] == r.headers["x-request-id"]


def test_unknown_cuisine(client):
    body = post(client, {"location": "BTM", "cuisines": ["martian"]}).json()
    assert body["error"] == "invalid_preference" and body["field"] == "cuisines"


@pytest.mark.parametrize(
    "payload, field",
    [
        ({"location": "BTM", "min_rating": 7}, "min_rating"),
        ({"location": "BTM", "budget": "cheap"}, "budget"),
        ({"location": "BTM", "top_k": 0}, "top_k"),
        ({"location": "BTM", "favourite_colour": "blue"}, "favourite_colour"),  # R-31: strict
        ({}, "location"),
        ({"location": "BTM", "additional_preferences": "x" * 301}, "additional_preferences"),
    ],
)
def test_invalid_fields(client, payload, field):
    r = post(client, payload)
    body = r.json()
    assert r.status_code == 422 and body["error"] == "invalid_request"
    assert field in [d["field"] for d in body["details"]]
    assert "x" * 301 not in r.text  # submitted values are not echoed back


def test_invalid_json(client):
    r = client.post(
        "/recommendations", content=b'{"location":', headers={"content-type": "application/json"}
    )
    assert r.status_code == 422 and r.json()["details"] == [
        {"field": "body", "message": "Request body is not valid JSON."}
    ]


def test_wrong_content_type(client):  # A-04
    r = client.post(
        "/recommendations", content=b'{"location":"BTM"}', headers={"content-type": "text/plain"}
    )
    assert r.status_code == 422 and r.json()["error"] == "invalid_request"


# --- Other HTTP errors ---
def test_wrong_method(client):  # A-02
    r = client.get("/recommendations")
    assert r.status_code == 405 and r.json()["error"] == "method_not_allowed"
    assert r.headers["allow"] == "POST" and r.json()["request_id"]


def test_unknown_route(client):  # A-03
    r = client.get("/nope")
    assert r.status_code == 404 and r.json()["error"] == "not_found" and r.json()["request_id"]


def test_body_too_large_declared(fixture_repo):  # A-05
    with client_for(fixture_repo, MAX_BODY_BYTES=1024) as c:
        r = post(c, {"location": "BTM", "additional_preferences": "x" * 2000})
    assert r.status_code == 413 and r.json()["error"] == "body_too_large"
    assert r.json()["request_id"] == r.headers["x-request-id"]


def test_body_too_large_chunked(fixture_repo):  # A-05, no Content-Length
    def chunks():
        yield b'{"location": "BTM", "x": "'
        for _ in range(4):
            yield b"a" * 500
        yield b'"}'

    with client_for(fixture_repo, MAX_BODY_BYTES=1024) as c:
        r = c.post(
            "/recommendations", content=chunks(), headers={"content-type": "application/json"}
        )
    assert r.status_code == 413 and r.json()["error"] == "body_too_large"


def test_unexpected_error_is_generic_500(fixture_repo, caplog):  # A-06
    ranker = FakeRanker(error=RuntimeError("secret internals"))
    with client_for(fixture_repo, ranker, ENABLE_LLM=True, GROQ_API_KEY="gsk_test") as c:
        r = post(c, {"location": "BTM"})
    assert r.status_code == 500 and r.json()["error"] == "internal_error"
    assert "secret internals" not in r.text and r.json()["request_id"] == r.headers["x-request-id"]
    assert "secret internals" in caplog.text  # the trace is in the log only


# --- Request IDs (A-07) ---
def test_caller_request_id_reused(client):
    r = post(client, {"location": "BTM"}, headers={"X-Request-ID": "trace-123"})
    assert r.headers["x-request-id"] == "trace-123" and r.json()["request_id"] == "trace-123"


@pytest.mark.parametrize("bad", ["has space", "x" * 65, "new\nline", ""])
def test_bad_request_id_replaced(client, bad):
    r = client.get("/health", headers={"X-Request-ID": bad} if "\n" not in bad else {})
    assert r.headers["x-request-id"] != bad and len(r.headers["x-request-id"]) == 12


def test_every_response_has_request_id(client):
    for r in (client.get("/health"), client.get("/meta/cuisines"), client.get("/nope")):
        assert r.headers.get("x-request-id")


def test_access_log_line(client, caplog):
    with caplog.at_level(logging.INFO, logger="app.middleware"):
        client.get("/health")
    record = next(r for r in caplog.records if r.getMessage() == "request finished")
    assert record.fields["status"] == 200 and record.fields["path"] == "/health"


# --- /meta (A-08) ---
@pytest.mark.parametrize(
    "path, key", [("/meta/locations", "locations"), ("/meta/cuisines", "cuisines")]
)
def test_meta_lists_sorted_unique(client, fixture_repo, path, key):
    items = client.get(path).json()[key]
    names = [i["name"] for i in items]
    assert names and all(names) and len(names) == len(set(names))
    assert names == sorted(names, key=str.casefold)
    assert all(i["count"] > 0 for i in items)


def test_meta_locations_match_data(client, fixture_repo):
    names = [i["name"] for i in client.get("/meta/locations").json()["locations"]]
    assert set(names) == set(fixture_repo.locations())


def test_meta_budgets(client):
    assert client.get("/meta/budgets").json()["budgets"] == [
        {"value": "low", "min_cost": None, "max_cost": 300},
        {"value": "medium", "min_cost": 301, "max_cost": 600},
        {"value": "high", "min_cost": 601, "max_cost": None},
    ]


def test_named_counts_cleans_entries():
    raw = [
        {"name": "b", "count": 1},
        {"name": " ", "count": 9},
        {"name": "A", "count": 2},
        {"name": "b", "count": 3},
        "junk",
        {"count": 4},
    ]
    assert [(n.name, n.count) for n in _named_counts(raw)] == [("A", 2), ("b", 4)]
    assert _named_counts(None) == []


# --- /health ---
def test_health_llm_disabled_is_still_ok(client):  # A-09
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {
        "status": "ok",
        "data": "ok",
        "restaurants": 40,
        "llm": "disabled",
        "llm_model": None,
    }


def test_health_llm_enabled(fixture_repo):
    with client_for(fixture_repo, ENABLE_LLM=True, GROQ_API_KEY="gsk_test") as c:
        body = c.get("/health").json()
    assert body["llm"] == "enabled" and body["llm_model"] == "openai/gpt-oss-120b"
    assert "gsk_test" not in str(body)


def test_missing_key_warned_at_startup(fixture_repo, caplog):  # S-03
    with caplog.at_level(logging.WARNING), client_for(fixture_repo, ENABLE_LLM=True):
        pass
    assert "GROQ_API_KEY is not set" in caplog.text


# --- Data loading (A-01) ---
def test_data_loaded_at_startup_from_path(tmp_path):
    with client_for(DATA_PATH=FIXTURE, META_PATH=tmp_path / "missing.json") as c:
        assert c.get("/health").json()["restaurants"] == 40
        assert post(c, {"location": "BTM", "top_k": 1}).status_code == 200


def test_data_missing_gives_503(tmp_path, caplog):
    with client_for(DATA_PATH=tmp_path / "missing.parquet") as c:
        health = c.get("/health")
        assert health.status_code == 503
        assert health.json()["data"] == "not_loaded" and health.json()["status"] == "unavailable"
        for r in (
            post(c, {"location": "BTM"}),
            c.get("/meta/locations"),
            c.get("/meta/cuisines"),
            c.get("/meta/budgets"),
        ):
            assert r.status_code == 503 and r.json()["error"] == "data_unavailable"
            assert r.headers["retry-after"] == "30" and r.json()["request_id"]
    assert "scripts/ingest.py" in caplog.text


# --- CORS (A-10) ---
def test_cors_allows_ui_origin(client):
    r = client.options(
        "/recommendations", headers={"Origin": UI_ORIGIN, "Access-Control-Request-Method": "POST"}
    )
    assert r.status_code == 200 and r.headers["access-control-allow-origin"] == UI_ORIGIN
    r = client.get("/health", headers={"Origin": UI_ORIGIN})
    assert r.headers["access-control-allow-origin"] == UI_ORIGIN
    assert "x-request-id" in r.headers["access-control-expose-headers"].lower()


def test_cors_blocks_other_origins(client):
    r = client.options(
        "/recommendations",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"},
    )
    assert "access-control-allow-origin" not in r.headers
    r = client.get("/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in r.headers


def test_cors_headers_on_error_responses(fixture_repo):
    with client_for(fixture_repo, MAX_BODY_BYTES=1024) as c:
        r = post(c, {"location": "BTM", "x": "y" * 2000}, headers={"Origin": UI_ORIGIN})
    assert r.status_code == 413 and r.headers["access-control-allow-origin"] == UI_ORIGIN


# --- OpenAPI ---
def test_openapi_lists_endpoints(client):
    paths = client.get("/openapi.json").json()["paths"]
    assert {
        "/recommendations",
        "/meta/locations",
        "/meta/cuisines",
        "/meta/budgets",
        "/health",
    } <= set(paths)
    assert client.get("/docs").status_code == 200


# --- Listing types ---
def test_meta_listing_types(client, fixture_repo):
    items = client.get("/meta/listing-types").json()["listing_types"]
    names = [i["name"] for i in items]
    assert set(names) == set(fixture_repo.listing_types()) and "Delivery" in names
    assert names == sorted(names, key=str.casefold) and all(i["count"] > 0 for i in items)


def test_recommendations_filtered_by_listing_type(client):
    body = post(client, {"location": "Indiranagar", "listing_types": ["buffet"], "top_k": 1}).json()
    assert body["items"] and "Buffet" in body["items"][0]["listing_types"]


def test_unknown_listing_type_is_422_with_choices(client):
    body = post(client, {"location": "BTM", "listing_types": ["Rooftop"]}).json()
    assert body["error"] == "invalid_preference" and body["field"] == "listing_types"
    assert "Delivery" in body["suggestions"]
