import { useRef } from 'react'
import { emptyTips } from '../lib/format'
import { EASE, gsap, useGSAP, withMotion } from '../lib/motion'
import type { RecommendationRequest, RecommendationResponse } from '../lib/types'
import { Icon } from './Icon'
import { Notice } from './Notice'
import { RestaurantCard } from './RestaurantCard'
import { SummaryCard } from './SummaryCard'

interface Props {
  result: RecommendationResponse
  payload: RecommendationRequest
  stale: boolean
  /** Phones: the form is above the results, so offer a way back to it. */
  onRefine: () => void
}

export function ResultsView({ result, payload, stale, onRefine }: Props) {
  const items = result.items ?? []
  const location = result.location || payload.location
  const ref = useRef<HTMLDivElement>(null)

  // Each new result: heading and notices settle in, then the cards are served one by one.
  useGSAP(
    () =>
      withMotion(() => {
        gsap
          .timeline({ defaults: { ease: EASE } })
          .from('[data-anim="lead"] > *', { y: 16, autoAlpha: 0, duration: 0.5, stagger: 0.08 })
          .from('article', { y: 32, autoAlpha: 0, duration: 0.65, stagger: 0.12 }, '-=0.25')
          .from(
            '[data-anim="rank"]',
            { scale: 0.3, rotate: -30, autoAlpha: 0, duration: 0.5, stagger: 0.12, ease: 'back.out(2.2)' },
            '<0.15',
          )
          .from('[data-anim="chip"]', { y: 6, autoAlpha: 0, duration: 0.3, stagger: 0.025 }, '<0.2')
      }),
    { scope: ref, dependencies: [result.request_id], revertOnUpdate: true },
  )

  return (
    <div ref={ref} className={`space-y-6 transition-opacity ${stale ? 'opacity-70' : ''}`}>
      <div data-anim="lead" className="space-y-6">
      <div className="space-y-2">
        <button
          type="button"
          onClick={onRefine}
          className="inline-flex items-center gap-1.5 rounded-xl border border-outline-variant px-3 py-1.5 text-label-md text-on-surface-variant hover:border-primary-container hover:text-primary lg:hidden"
        >
          <Icon name="tune" size={16} />
          Refine search
        </button>
        <h1 className="font-serif text-headline-lg-mobile font-semibold text-on-surface md:text-headline-lg">
          Top picks in {location}
        </h1>
        <p className="text-body-md text-on-surface-variant">
          Ranked for your preferences, with a note on why each place fits.
        </p>
      </div>

      {stale && (
        <Notice tone="info" title="Your preferences have changed.">
          Click <strong className="text-on-surface">Get recommendations</strong> to update these results.
        </Notice>
      )}

      {(result.notes ?? []).map((note) => (
        <Notice key={note} tone="info" title={note} />
      ))}

      {(result.relaxations ?? []).length > 0 && (
        <Notice tone="warning" title="Some filters were loosened to find enough places:">
          <ul className="list-inside list-disc">
            {result.relaxations.map((r) => (
              <li key={r}>{r}</li>
            ))}
          </ul>
        </Notice>
      )}

      {items.length === 0 ? (
        <Notice tone="warning" title={result.summary || 'No restaurants match these preferences.'}>
          <p className="mb-1 font-medium text-on-surface">Things to try:</p>
          <ul className="list-inside list-disc">
            {emptyTips(payload).map((t) => (
              <li key={t}>{t}</li>
            ))}
          </ul>
        </Notice>
      ) : !result.ai_generated ? (
        <Notice
          tone="info"
          title="AI explanations are unavailable right now, so these are the top-rated matches with standard descriptions."
        />
      ) : (
        result.summary && <SummaryCard summary={result.summary} />
      )}
      </div>

      <div className="space-y-5">
        {items.map((item) => (
          <RestaurantCard
            key={item.restaurant_id}
            item={item}
            showFallbackNote={result.ai_generated && !item.ai_explanation}
          />
        ))}
      </div>

      <p className="pt-2 text-label-sm text-outline">
        {result.candidates_considered ?? 0} candidates considered · request {result.request_id}
      </p>
    </div>
  )
}
