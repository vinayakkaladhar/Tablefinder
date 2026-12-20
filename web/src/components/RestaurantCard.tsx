import { cardSubtitle, formatCost, safeUrl } from '../lib/format'
import type { RecommendationItem } from '../lib/types'
import { Evidence } from './Evidence'

const num = new Intl.NumberFormat('en-IN')

/** One ranked recommendation. All text goes through React, so nothing is rendered as HTML (UI-14). */
export function RestaurantCard({ item, showFallbackNote }: { item: RecommendationItem; showFallbackNote: boolean }) {
  const url = safeUrl(item.url)
  const highlights = (item.fit_highlights ?? []).filter((h) => String(h).trim())
  const listing = (item.listing_types ?? []).filter((t) => String(t).trim())
  const services = [item.book_table && 'Table booking', item.online_order && 'Online ordering'].filter(
    (s): s is string => Boolean(s),
  )

  return (
    <article className="card p-6 transition-[border-color,translate] duration-300 hover:-translate-y-0.5 hover:border-outline" aria-label={`#${item.rank} ${item.name}`}>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex min-w-0 items-center gap-3.5">
          <div data-anim="rank" className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-primary-container text-label-lg font-semibold text-on-primary-fixed shadow-sm">
            #{item.rank}
          </div>
          <div className="min-w-0">
            <h3 className="font-serif text-headline-md font-semibold break-words text-on-surface">{item.name}</h3>
            <p className="mt-0.5 text-body-sm break-words text-on-surface-variant">{cardSubtitle(item)}</p>
          </div>
        </div>
        <div className="flex shrink-0 items-center gap-1.5 text-label-lg text-primary">
          {item.rating === null ? (
            <span className="text-body-sm text-outline">Not rated yet</span>
          ) : (
            <>
              <span>★ {item.rating.toFixed(1)}</span>
              <span className="text-body-sm text-outline">
                ({num.format(item.votes ?? 0)} {item.votes === 1 ? 'vote' : 'votes'})
              </span>
            </>
          )}
        </div>
      </div>

      <div className="my-4 border-t border-outline-variant" />

      <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
        <span className="text-body-md font-semibold text-on-surface">
          {formatCost(item.cost_for_two)}
          {services.length > 0 && (
            <span className="ml-2 text-body-sm font-normal text-outline">· {services.join(' · ')}</span>
          )}
        </span>
        {listing.length > 0 && (
          <div className="flex flex-wrap items-center gap-2">
            {listing.map((t) => (
              <span
                key={t}
                className="rounded-full border border-outline-variant bg-surface-container-high px-3 py-0.5 text-label-sm text-on-surface-variant"
              >
                {t}
              </span>
            ))}
          </div>
        )}
      </div>

      <p className="mb-4 text-body-md break-words text-on-surface-variant">{item.explanation}</p>
      <Evidence item={item} />
      {showFallbackNote && (
        <p className="-mt-2 mb-4 text-body-sm text-outline italic">
          Standard description: the AI explanation for this place was not usable.
        </p>
      )}

      {(highlights.length > 0 || url) && (
        <div className="flex flex-wrap items-center justify-between gap-4 pt-1">
          <div className="flex flex-wrap items-center gap-2">
            {highlights.map((h, i) => (
              <span
                key={`${h}-${i}`}
                data-anim="chip"
                className="rounded-full border border-secondary/30 bg-secondary-container/30 px-3 py-1 text-label-sm text-secondary"
              >
                {h}
              </span>
            ))}
          </div>
          {url && (
            <a
              href={url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex shrink-0 items-center gap-1 text-label-lg text-primary hover:underline"
            >
              <span>View on Zomato</span>
              <span aria-hidden="true">↗</span>
            </a>
          )}
        </div>
      )}
    </article>
  )
}
