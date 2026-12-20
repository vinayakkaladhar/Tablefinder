// Shapes of the FastAPI responses (app/models.py).

export type BudgetTier = 'low' | 'medium' | 'high'

export interface NamedCount {
  name: string
  count: number
}

export interface BudgetOption {
  value: BudgetTier
  min_cost: number | null // ₹ for two, inclusive
  max_cost: number | null // ₹ for two, inclusive; null = no upper bound
}

export interface Meta {
  locations: NamedCount[]
  cuisines: NamedCount[] // lowercase names
  listingTypes: NamedCount[]
  budgets: BudgetOption[]
}

/** Body of POST /recommendations (UserPreferences). Empty choices are left out. */
export interface RecommendationRequest {
  location: string
  top_k: number
  budget?: BudgetTier
  cuisines?: string[]
  listing_types?: string[]
  min_rating?: number
  additional_preferences?: string
}

export interface RecommendationItem {
  rank: number
  restaurant_id: string
  name: string
  locality: string
  cuisines: string[]
  cuisines_display: string | null
  rating: number | null
  votes: number
  cost_for_two: number | null
  rest_type: string | null
  listing_types: string[]
  explanation: string
  fit_highlights: string[]
  ai_explanation: boolean // false when the explanation is the template fallback
  url: string | null
  // Evidence from the dataset, shown next to the explanation.
  popular_dishes?: string[]
  review_snippets?: string[]
  review_cited?: boolean // the AI explanation draws on review_snippets[0]
  online_order?: boolean | null
  book_table?: boolean | null
}

export interface RecommendationResponse {
  items: RecommendationItem[]
  summary: string | null
  location: string
  relaxations: string[]
  notes: string[]
  ai_generated: boolean
  candidates_considered: number
  request_id: string
}

export interface ErrorBody {
  error: string
  message: string
  request_id: string
  field?: string
  suggestions?: string[]
  details?: { field: string; message: string }[]
}
