import { describe, expect, it } from 'vitest'
import {
  EMPTY_PREFERENCES,
  budgetLabel,
  buildPayload,
  cardSubtitle,
  cuisineLabel,
  emptyTips,
  formatCost,
  formatRating,
  safeUrl,
} from './format'
import type { RecommendationItem } from './types'

describe('format', () => {
  it('formats ratings and costs, including missing values (UI-12)', () => {
    expect(formatRating(4.2, 1500)).toBe('★ 4.2 (1,500 votes)')
    expect(formatRating(4, 1)).toBe('★ 4.0 (1 vote)')
    expect(formatRating(null, 10)).toBe('Not rated yet')
    expect(formatCost(1400)).toBe('₹1,400 for two')
    expect(formatCost(null)).toBe('Cost not available')
  })

  it('labels cuisines and budgets', () => {
    expect(cuisineLabel('north indian')).toBe('North Indian')
    expect(cuisineLabel('bbq')).toBe('BBQ')
    expect(budgetLabel(null)).toBe('Any')
    expect(budgetLabel({ value: 'low', min_cost: null, max_cost: 300 })).toBe('Low · up to ₹300')
    expect(budgetLabel({ value: 'medium', min_cost: 301, max_cost: 600 })).toBe('Medium · ₹301–₹600')
    expect(budgetLabel({ value: 'high', min_cost: 601, max_cost: null })).toBe('High · ₹601+')
  })

  it('builds the subtitle, skipping missing parts', () => {
    const item = { cuisines: ['italian', 'pizza'], cuisines_display: null, rest_type: null, locality: 'BTM' }
    expect(cardSubtitle(item as unknown as RecommendationItem)).toBe('Italian, Pizza · BTM')
  })

  it('leaves empty choices out of the payload', () => {
    expect(buildPayload({ ...EMPTY_PREFERENCES, location: 'BTM', notes: '   ' })).toEqual({ location: 'BTM', top_k: 5 })
    expect(
      buildPayload({
        location: 'BTM',
        budget: 'low',
        cuisines: ['chinese'],
        listingTypes: ['Delivery'],
        minRating: 4,
        notes: ' quick lunch ',
      }),
    ).toEqual({
      location: 'BTM',
      top_k: 5,
      budget: 'low',
      cuisines: ['chinese'],
      listing_types: ['Delivery'],
      min_rating: 4,
      additional_preferences: 'quick lunch',
    })
    expect(buildPayload({ ...EMPTY_PREFERENCES, location: 'BTM', notes: 'x'.repeat(400) }).additional_preferences).toHaveLength(300)
  })

  it('suggests tips for the filters that were set (UI-07)', () => {
    expect(emptyTips({ location: 'BTM', top_k: 5, min_rating: 4.5 })).toEqual([
      'Lower the minimum rating.',
      'Try a nearby or larger area, such as a whole neighbourhood.',
    ])
  })

  it('only allows https links', () => {
    expect(safeUrl('https://www.zomato.com/x')).toBe('https://www.zomato.com/x')
    expect(safeUrl('javascript:alert(1)')).toBeNull()
    expect(safeUrl('http://x.com')).toBeNull()
    expect(safeUrl(null)).toBeNull()
  })
})
