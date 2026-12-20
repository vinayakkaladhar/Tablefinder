import { useRef } from 'react'
import { ApiError, InvalidInput } from '../lib/api'
import { gsap, useGSAP, withMotion } from '../lib/motion'
import { cuisineLabel, fieldLabel } from '../lib/format'
import { Icon } from './Icon'
import { Notice } from './Notice'

const SUGGESTABLE_FIELDS = ['location', 'cuisines', 'listing_types']

// The cutlery mark rocks gently while a request runs: motion that says "working".
function useFloat() {
  const ref = useRef<HTMLDivElement>(null)
  useGSAP(
    () =>
      withMotion(() => {
        gsap.to(ref.current, { y: -6, rotate: -4, duration: 1.8, ease: 'sine.inOut', yoyo: true, repeat: -1 })
      }),
    { scope: ref },
  )
  return ref
}

export function StartState() {
  return (
    <div className="card flex flex-col items-center px-6 py-16 text-center">
      <div className="mb-5 flex h-16 w-16 items-center justify-center rounded-full border border-outline-variant bg-surface-container-high">
        <Icon name="restaurant" size={30} className="text-primary" />
      </div>
      <h2 className="font-serif text-headline-md font-semibold text-on-surface">Where shall we eat tonight?</h2>
      <p className="mt-2 max-w-md text-body-md text-on-surface-variant">
        Choose a location and any other preferences, then click{' '}
        <strong className="text-on-surface">Get recommendations</strong>.
      </p>
    </div>
  )
}

export function LoadingState() {
  const floatRef = useFloat()
  return (
    <div className="space-y-5" aria-busy="true">
      <p role="status" className="flex items-center gap-3 text-body-md text-on-surface-variant">
        <span ref={floatRef} className="inline-flex text-primary">
          <Icon name="restaurant" size={22} />
        </span>
        Finding the best places…
      </p>
      {[0, 1, 2].map((i) => (
        <div key={i} className="card shimmer space-y-4 p-6">
          <div className="flex items-center gap-3.5">
            <div className="h-9 w-9 rounded-full bg-surface-container-high" />
            <div className="space-y-2">
              <div className="h-5 w-48 rounded bg-surface-container-high" />
              <div className="h-3 w-64 rounded bg-surface-container-high" />
            </div>
          </div>
          <div className="border-t border-outline-variant" />
          <div className="h-3 w-full rounded bg-surface-container-high" />
          <div className="h-3 w-4/5 rounded bg-surface-container-high" />
        </div>
      ))}
    </div>
  )
}

export function ErrorState({
  error,
  onSuggestion,
}: {
  error: ApiError
  onSuggestion: (field: string, value: string) => void
}) {
  const invalid = error instanceof InvalidInput ? error : null
  const unavailable = error.name === 'ApiUnavailable'
  const title = unavailable
    ? 'Service unavailable, please try again.'
    : invalid
      ? error.message
      : 'Something went wrong.'

  return (
    <Notice tone="error" title={title}>
      <div className="space-y-3">
        {!invalid && <p>{error.message}</p>}
        {invalid?.details.map((d) => (
          <p key={`${d.field}-${d.message}`}>
            {d.field}: {d.message}
          </p>
        ))}
        {invalid && invalid.suggestions.length > 0 && invalid.field && SUGGESTABLE_FIELDS.includes(invalid.field) && (
          <div>
            <p className="mb-2 text-on-surface">Try a different {fieldLabel(invalid.field)}:</p>
            <div className="flex flex-wrap gap-2">
              {invalid.suggestions.map((s) => (
                <button
                  key={s}
                  type="button"
                  onClick={() => onSuggestion(invalid.field!, s)}
                  className="rounded-xl border border-outline-variant px-3 py-1.5 text-label-md text-on-surface hover:border-primary-container hover:text-primary"
                >
                  {invalid.field === 'cuisines' ? cuisineLabel(s) : s}
                </button>
              ))}
            </div>
          </div>
        )}
        {error.requestId && <p className="text-label-sm text-outline">Request ID: {error.requestId}</p>}
      </div>
    </Notice>
  )
}
