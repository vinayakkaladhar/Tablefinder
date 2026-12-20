import type { RecommendationItem } from '../lib/types'
import { Icon } from './Icon'

/**
 * What the explanation rests on, straight from the dataset: the diner review the AI
 * cited, what people order, and the other review excerpts. Text only (UI-14).
 */
export function Evidence({ item }: { item: RecommendationItem }) {
  const reviews = (item.review_snippets ?? []).filter((r) => r.trim())
  const dishes = (item.popular_dishes ?? []).filter((d) => d.trim())
  const cited = item.review_cited && reviews.length > 0 ? reviews[0] : null
  const others = cited ? reviews.slice(1) : reviews

  if (!cited && dishes.length === 0 && others.length === 0) return null

  return (
    <div className="mb-4 space-y-3">
      {cited && (
        <figure className="border-l-2 border-primary-container/60 pl-4">
          <blockquote className="text-body-md text-on-surface">“{cited}”</blockquote>
          <figcaption className="mt-1 text-label-md text-outline">From a diner review</figcaption>
        </figure>
      )}

      {dishes.length > 0 && (
        <p className="flex flex-wrap items-baseline gap-x-2 text-body-sm">
          <span className="inline-flex items-center gap-1 text-outline">
            <Icon name="restaurant" size={14} />
            Diners order
          </span>
          <span className="text-on-surface-variant">{dishes.join(' · ')}</span>
        </p>
      )}

      {others.length > 0 && (
        <details className="group">
          <summary className="inline-flex cursor-pointer list-none items-center gap-1 text-label-md text-on-surface-variant hover:text-primary [&::-webkit-details-marker]:hidden">
            <Icon name="expand_more" size={16} className="transition-transform group-open:rotate-180" />
            {cited ? 'Another diner review' : others.length === 1 ? 'Read a diner review' : `Read ${others.length} diner reviews`}
          </summary>
          <ul className="mt-2 space-y-2">
            {others.map((r, i) => (
              <li key={i} className="border-l-2 border-outline-variant pl-4 text-body-sm text-on-surface-variant">
                “{r}”
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  )
}
