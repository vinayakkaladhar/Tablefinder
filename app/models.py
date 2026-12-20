"""Pydantic models shared across the app. See docs/architecture.md §3, §4, §7."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

BudgetTier = Literal["low", "medium", "high"]
MAX_CUISINES = 10
MAX_LISTING_TYPES = 10
MAX_NOTES_CHARS = 300


class Restaurant(BaseModel):
    """One cleaned, deduplicated restaurant (a row of restaurants.parquet)."""

    model_config = ConfigDict(extra="forbid")

    restaurant_id: str = Field(pattern=r"^r_[0-9a-f]{12}$")
    name: str = Field(min_length=1)
    address: str | None = None
    locality: str = Field(min_length=1)
    areas: list[str] = Field(default_factory=list)
    cuisines: list[str] = Field(default_factory=list)
    cuisines_display: str | None = None
    rating: float | None = Field(default=None, ge=0, le=5)
    votes: int = Field(default=0, ge=0)
    cost_for_two: int | None = Field(default=None, gt=0)
    budget_tier: Literal["low", "medium", "high"] | None = None
    rest_type: str | None = None
    tags: list[str] = Field(default_factory=list)
    online_order: bool | None = None
    book_table: bool | None = None
    popular_dishes: list[str] = Field(default_factory=list)
    listing_types: list[str] = Field(default_factory=list)
    review_snippets: list[str] = Field(default_factory=list)
    url: str | None = None


class UserPreferences(BaseModel):
    """What the user asks for (architecture.md §4.1). Edge cases R-10 … R-32."""

    # Unknown fields are rejected so a typo such as "cuisine" is not silently ignored (R-31).
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    location: str = Field(min_length=1, max_length=100)
    budget: BudgetTier | None = None
    cuisines: list[str] = Field(default_factory=list, max_length=MAX_CUISINES)
    # Zomato listing types, e.g. "Delivery", "Dine-out", "Buffet". Any one must match.
    listing_types: list[str] = Field(default_factory=list, max_length=MAX_LISTING_TYPES)
    min_rating: float = Field(0.0, ge=0, le=5)
    additional_preferences: str | None = Field(None, max_length=MAX_NOTES_CHARS)
    top_k: int = Field(5, ge=1, le=10)

    @field_validator("budget", mode="before")
    @classmethod
    def _lower_budget(cls, value: object) -> object:
        if isinstance(value, str):
            value = value.strip().lower()
            return value or None
        return value

    @field_validator("cuisines", mode="before")
    @classmethod
    def _clean_cuisines(cls, value: object) -> object:
        if isinstance(value, str):  # accept "italian, chinese" as well as a list
            value = value.split(",")
        if not isinstance(value, list):
            return value
        seen: dict[str, None] = {}
        for item in value:
            if isinstance(item, str) and item.strip():
                seen.setdefault(" ".join(item.split()).lower(), None)
        return list(seen)

    @field_validator("listing_types", mode="before")
    @classmethod
    def _clean_listing_types(cls, value: object) -> object:
        # Same shape rules as cuisines; case is kept, the normalizer matches it.
        if isinstance(value, str):
            value = value.split(",")
        if not isinstance(value, list):
            return value
        seen: dict[str, None] = {}
        for item in value:
            if isinstance(item, str) and item.strip():
                seen.setdefault(" ".join(item.split()), None)
        return list(seen)

    @field_validator("additional_preferences", mode="after")
    @classmethod
    def _empty_notes_to_none(cls, value: str | None) -> str | None:
        return value or None


# --- LLM output (architecture.md §6.3) ---
class RankedPick(BaseModel):
    restaurant_id: str = Field(description="The candidate's id, copied exactly.")
    name: str = Field(description="The candidate's name, copied exactly.")
    rank: int = Field(description="1 for the best fit, then 2, 3, …")
    explanation: str = Field(
        description="1–2 sentences on why it fits, citing facts from the data."
    )
    fit_highlights: list[str] = Field(
        description="2–4 very short facts from the data, e.g. 'Italian', '₹700 for two', '4.3★'."
    )
    review: int | None = Field(
        default=None,
        description="Number (1 = first) of the candidate review that supports the explanation, "
        "or null.",
    )


class LLMRecommendation(BaseModel):
    picks: list[RankedPick]
    summary: str = Field(description="2–3 sentences comparing the top choices.")


# --- API response (architecture.md §7.2) ---
class RecommendationItem(BaseModel):
    rank: int
    restaurant_id: str
    name: str
    locality: str
    cuisines: list[str]
    cuisines_display: str | None
    rating: float | None
    votes: int
    cost_for_two: int | None
    rest_type: str | None
    listing_types: list[str] = Field(default_factory=list)  # e.g. ["Delivery", "Dine-out"]
    explanation: str
    fit_highlights: list[str]
    ai_explanation: bool  # False when the explanation is the template fallback
    url: str | None = None
    # Evidence from the dataset, shown next to the explanation so it can be checked.
    popular_dishes: list[str] = Field(default_factory=list)  # what diners order most
    review_snippets: list[str] = Field(default_factory=list)  # short diner review excerpts
    # True when the AI explanation draws on review_snippets[0] (the model named it).
    review_cited: bool = False
    online_order: bool | None = None
    book_table: bool | None = None


class RecommendationResponse(BaseModel):
    items: list[RecommendationItem]
    summary: str | None
    location: str
    relaxations: list[str]  # filters that were loosened, as user-facing sentences
    notes: list[str]  # input corrections, e.g. typo fixes
    ai_generated: bool  # True when the ranking and explanations came from the LLM
    candidates_considered: int
    request_id: str


# --- API-only response models (architecture.md §7) ---
class NamedCount(BaseModel):
    name: str
    count: int  # number of restaurants


class LocationsResponse(BaseModel):
    locations: list[NamedCount]  # sorted by name


class CuisinesResponse(BaseModel):
    cuisines: list[NamedCount]  # sorted by name, lowercase


class ListingTypesResponse(BaseModel):
    listing_types: list[NamedCount]  # sorted by name, e.g. "Buffet", "Delivery"


class BudgetOption(BaseModel):
    value: Literal["low", "medium", "high"]
    min_cost: int | None  # ₹ for two, inclusive
    max_cost: int | None  # ₹ for two, inclusive; None = no upper bound


class BudgetsResponse(BaseModel):
    budgets: list[BudgetOption]


class HealthResponse(BaseModel):
    status: Literal["ok", "unavailable"]
    data: Literal["ok", "not_loaded"]
    restaurants: int
    llm: Literal["enabled", "disabled"]
    llm_model: str | None


class ErrorResponse(BaseModel):
    error: str  # machine-readable code, e.g. "invalid_preference"
    message: str  # human-readable
    request_id: str
    field: str | None = None  # for invalid_preference
    suggestions: list[str] | None = None  # for invalid_preference
    details: list[dict[str, str]] | None = None  # for invalid_request
