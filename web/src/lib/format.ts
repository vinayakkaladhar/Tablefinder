// Display helpers, ported from the former ui/formatting.py. Pure, so they are unit-tested.
import type { BudgetOption, BudgetTier, NamedCount, RecommendationItem, RecommendationRequest } from './types'

export const MAX_NOTES_CHARS = 300 // same limit as the API (UserPreferences.additional_preferences)
export const MAX_CUISINES = 10
export const TOP_K = 5

const ACRONYMS: Record<string, string> = { bbq: 'BBQ' }
const num = new Intl.NumberFormat('en-IN')

export function formatRating(rating: number | null, votes: number | null): string {
  if (rating === null || rating === undefined) return 'Not rated yet' // UI-12
  const count = votes ?? 0
  return `★ ${rating.toFixed(1)} (${num.format(count)} ${count === 1 ? 'vote' : 'votes'})`
}

export function formatCost(cost: number | null): string {
  return cost === null || cost === undefined ? 'Cost not available' : `₹${num.format(cost)} for two`
}

/** 'north indian' -> 'North Indian', 'bbq' -> 'BBQ'. */
export function cuisineLabel(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .map((w) => ACRONYMS[w] ?? w.charAt(0).toUpperCase() + w.slice(1))
    .join(' ')
}

/** A /meta/budgets entry -> 'Medium · ₹301–₹600'. null -> 'Any'. */
export function budgetLabel(option: BudgetOption | null): string {
  if (!option) return 'Any'
  const name = option.value.charAt(0).toUpperCase() + option.value.slice(1)
  const { min_cost: low, max_cost: high } = option
  if (low === null && high !== null) return `${name} · up to ₹${num.format(high)}`
  if (high === null && low !== null) return `${name} · ₹${num.format(low)}+`
  return `${name} · ₹${num.format(low ?? 0)}–₹${num.format(high ?? 0)}`
}

export function locationLabel(entry: NamedCount): string {
  return `${entry.name} (${num.format(entry.count)})`
}

/** 'Italian, Pizza · Casual Dining · Koramangala 5th Block', skipping missing parts. */
export function cardSubtitle(item: RecommendationItem): string {
  const cuisines = item.cuisines_display || (item.cuisines ?? []).map(cuisineLabel).join(', ')
  return [cuisines, item.rest_type, item.locality].filter(Boolean).join(' · ')
}

export interface Preferences {
  location: string | null
  budget: BudgetTier | null
  cuisines: string[]
  listingTypes: string[]
  minRating: number
  notes: string
}

export const EMPTY_PREFERENCES: Preferences = {
  location: null,
  budget: null,
  cuisines: [],
  listingTypes: [],
  minRating: 0,
  notes: '',
}

/** The /recommendations body. Empty choices are left out, so the API uses its defaults. */
export function buildPayload(p: Preferences, topK = TOP_K): RecommendationRequest {
  const payload: RecommendationRequest = { location: p.location ?? '', top_k: topK }
  if (p.budget) payload.budget = p.budget
  if (p.cuisines.length) payload.cuisines = [...p.cuisines]
  if (p.listingTypes.length) payload.listing_types = [...p.listingTypes]
  if (p.minRating > 0) payload.min_rating = p.minRating
  const notes = p.notes.trim().slice(0, MAX_NOTES_CHARS)
  if (notes) payload.additional_preferences = notes
  return payload
}

/** Suggestions for an empty result, based on which filters were set (UI-07). */
export function emptyTips(payload: RecommendationRequest): string[] {
  const tips: string[] = []
  if (payload.min_rating) tips.push('Lower the minimum rating.')
  if (payload.budget) tips.push('Choose a different budget, or Any.')
  if (payload.cuisines?.length) tips.push('Pick fewer or different cuisines.')
  if (payload.listing_types?.length) tips.push('Remove the listing-type filter.')
  tips.push('Try a nearby or larger area, such as a whole neighbourhood.')
  return tips
}

export function fieldLabel(field: string | null): string {
  return (
    { location: 'location', cuisines: 'cuisine', listing_types: 'listing type' } as Record<string, string>
  )[field ?? ''] ?? 'choice'
}

/** Only https links are shown. */
export function safeUrl(url: string | null | undefined): string | null {
  return typeof url === 'string' && url.startsWith('https://') ? url : null
}

export function samePayload(a: RecommendationRequest | null, b: RecommendationRequest): boolean {
  return a !== null && JSON.stringify(a) === JSON.stringify(b)
}
