// The app talks to the API only through this module. HTTP outcomes become plain
// results or one of three errors, so components never look at status codes.
import type {
  ErrorBody,
  Meta,
  RecommendationRequest,
  RecommendationResponse,
} from './types'

export const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? '/api').replace(/\/$/, '')
// The API's own LLM timeout is 30 s; leave room for retrieval and the network.
const TIMEOUT_MS = 45_000

/** The API answered, but not with something the app can use. */
export class ApiError extends Error {
  readonly requestId: string | null
  constructor(message: string, requestId: string | null = null) {
    super(message)
    this.name = 'ApiError'
    this.requestId = requestId
  }
}

/** The API cannot be reached, timed out, or is not ready (UI-01). */
export class ApiUnavailable extends ApiError {
  constructor(message: string, requestId: string | null = null) {
    super(message, requestId)
    this.name = 'ApiUnavailable'
  }
}

/** 422: the API rejected a preference, possibly with suggestions (UI-06). */
export class InvalidInput extends ApiError {
  readonly field: string | null
  readonly suggestions: string[]
  readonly details: { field: string; message: string }[]
  constructor(body: Partial<ErrorBody>, requestId: string | null) {
    super(body.message || 'Some choices are not valid.', requestId)
    this.name = 'InvalidInput'
    this.field = body.field ?? null
    this.suggestions = body.suggestions ?? []
    this.details = body.details ?? []
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...init,
      signal: AbortSignal.timeout(TIMEOUT_MS),
    })
  } catch (err) {
    if (err instanceof DOMException && err.name === 'TimeoutError') {
      throw new ApiUnavailable('The service took too long to answer. Please try again.')
    }
    throw new ApiUnavailable(
      `The recommendation service is not reachable at ${API_BASE_URL}. Is the API running?`,
    )
  }

  let body: unknown = null
  try {
    body = await response.json()
  } catch {
    body = null
  }
  const obj = body && typeof body === 'object' ? (body as Partial<ErrorBody>) : null
  const requestId = response.headers.get('x-request-id') ?? obj?.request_id ?? null

  if (response.ok && obj) return body as T
  const message = obj?.message || `Unexpected response (${response.status}).`
  if (response.status === 422 && obj) throw new InvalidInput(obj, requestId)
  // A dev-server proxy answers 500/502 when the API itself is down.
  if ([502, 503, 504].includes(response.status) || (response.status === 500 && !obj)) {
    throw new ApiUnavailable(obj ? message : 'The recommendation service is not reachable. Is the API running?', requestId)
  }
  throw new ApiError(message, requestId)
}

export async function fetchMeta(): Promise<Meta> {
  const [locations, cuisines, listingTypes, budgets] = await Promise.all([
    request<{ locations: Meta['locations'] }>('/meta/locations'),
    request<{ cuisines: Meta['cuisines'] }>('/meta/cuisines'),
    request<{ listing_types: Meta['listingTypes'] }>('/meta/listing-types'),
    request<{ budgets: Meta['budgets'] }>('/meta/budgets'),
  ])
  return {
    locations: locations.locations,
    cuisines: cuisines.cuisines,
    listingTypes: listingTypes.listing_types,
    budgets: budgets.budgets,
  }
}

export function recommend(payload: RecommendationRequest): Promise<RecommendationResponse> {
  return request('/recommendations', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
}
