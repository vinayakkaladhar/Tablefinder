import { useCallback, useEffect, useRef, useState } from 'react'
import { Footer, Header } from './components/Layout'
import { Notice } from './components/Notice'
import { PreferencesPanel } from './components/PreferencesPanel'
import { ResultsView } from './components/ResultsView'
import { ErrorState, LoadingState, StartState } from './components/States'
import { ApiError, fetchMeta, recommend } from './lib/api'
import { EASE, gsap, useGSAP, withMotion } from './lib/motion'
import { EMPTY_PREFERENCES, buildPayload, samePayload, type Preferences } from './lib/format'
import type { Meta, RecommendationRequest, RecommendationResponse } from './lib/types'

type MetaState = { status: 'loading' } | { status: 'ready'; meta: Meta } | { status: 'error'; error: ApiError }

function asApiError(err: unknown): ApiError {
  return err instanceof ApiError ? err : new ApiError(err instanceof Error ? err.message : String(err))
}

export default function App() {
  const [metaState, setMetaState] = useState<MetaState>({ status: 'loading' })
  const [prefs, setPrefs] = useState<Preferences>(EMPTY_PREFERENCES)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<ApiError | null>(null)
  const [result, setResult] = useState<{ data: RecommendationResponse; payload: RecommendationRequest } | null>(null)
  const inFlight = useRef(false)
  const resultsRef = useRef<HTMLElement>(null)
  const panelRef = useRef<HTMLElement>(null)
  const rootRef = useRef<HTMLDivElement>(null)

  // Entrance, once: header, then the panel and the intro, gently rising into place.
  useGSAP(
    () =>
      withMotion(() => {
        gsap
          .timeline({ defaults: { ease: EASE } })
          .from('[data-anim="header"]', { y: -16, autoAlpha: 0, duration: 0.6 })
          .from('[data-anim="intro"] > *', { y: 24, autoAlpha: 0, duration: 0.7, stagger: 0.1 }, '-=0.3')
          .from('[data-anim="panel"]', { x: -24, autoAlpha: 0, duration: 0.7 }, '<')
      }),
    { scope: rootRef },
  )

  const loadMeta = useCallback(() => {
    fetchMeta().then(
      (meta) => setMetaState({ status: 'ready', meta }),
      (err) => setMetaState({ status: 'error', error: asApiError(err) }), // UI-02
    )
  }, [])

  useEffect(loadMeta, [loadMeta])

  const retryMeta = () => {
    setMetaState({ status: 'loading' })
    loadMeta()
  }

  const search = useCallback(async (p: Preferences) => {
    if (!p.location || inFlight.current) return // UI-03, UI-04: one request at a time
    inFlight.current = true
    const payload = buildPayload(p)
    setBusy(true)
    setError(null)
    if (window.matchMedia?.('(max-width: 1023px)').matches) {
      resultsRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    }
    try {
      const data = await recommend(payload)
      setResult({ data, payload })
    } catch (err) {
      setError(asApiError(err))
    } finally {
      inFlight.current = false
      setBusy(false)
    }
  }, [])

  // Clicking a suggestion fills the field and searches again (UI-06).
  const applySuggestion = (field: string, value: string) => {
    const next: Preferences =
      field === 'location'
        ? { ...prefs, location: value }
        : field === 'cuisines'
          ? { ...prefs, cuisines: [value] }
          : { ...prefs, listingTypes: [value] }
    setPrefs(next)
    void search(next)
  }

  const stale = result !== null && !samePayload(result.payload, buildPayload(prefs)) // UI-16

  return (
    <div ref={rootRef} className="flex min-h-screen flex-col">
      <Header />
      <main className="relative w-full flex-1">
        <div className="candle-glow pointer-events-none absolute inset-x-0 top-0 h-80" />
        <div className="relative mx-auto max-w-7xl px-4 py-8 sm:px-6 lg:px-8 lg:py-10">
          {metaState.status === 'error' ? (
            <div className="mx-auto max-w-xl space-y-4">
              <Notice tone="error" title="Could not load the choices for the form.">
                {metaState.error.message}
              </Notice>
              <button
                type="button"
                onClick={retryMeta}
                className="rounded-xl bg-primary-container px-5 py-2.5 text-label-lg font-medium text-on-primary-fixed hover:brightness-110"
              >
                Retry
              </button>
            </div>
          ) : (
            <>
            {!result && !busy && !error && (
              <div className="mb-6 space-y-1.5 lg:hidden">
                <h1 className="font-serif text-display-lg-mobile font-semibold tracking-tight text-on-surface">
                  Find a restaurant in Bangalore
                </h1>
                <p className="text-body-md text-on-surface-variant">
                  Pick a neighbourhood and what you feel like. An AI model ranks the best matches and says why.
                </p>
              </div>
            )}
            <div className="grid grid-cols-1 items-start gap-8 lg:grid-cols-12">
              <aside ref={panelRef} data-anim="panel" className="scroll-mt-24 lg:sticky lg:top-24 lg:col-span-4">
                {metaState.status === 'loading' ? (
                  <div className="card shimmer h-[34rem] p-6" aria-busy="true">
                    <p className="text-body-md text-on-surface-variant">Loading choices…</p>
                  </div>
                ) : (
                  <PreferencesPanel
                    meta={metaState.meta}
                    prefs={prefs}
                    onChange={setPrefs}
                    onSubmit={() => void search(prefs)}
                    onReset={() => setPrefs(EMPTY_PREFERENCES)}
                    busy={busy}
                  />
                )}
              </aside>

              <section ref={resultsRef} className="scroll-mt-24 space-y-6 lg:col-span-8" aria-live="polite">
                {busy ? (
                  <LoadingState />
                ) : error ? (
                  <ErrorState error={error} onSuggestion={applySuggestion} />
                ) : result ? (
                  <ResultsView
                    result={result.data}
                    payload={result.payload}
                    stale={stale}
                    onRefine={() => {
                      panelRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
                      panelRef.current?.querySelector<HTMLInputElement>('input')?.focus({ preventScroll: true })
                    }}
                  />
                ) : (
                  <div data-anim="intro" className="space-y-6">
                    <div className="hidden space-y-2 lg:block">
                      <h1 className="font-serif text-display-lg-mobile font-semibold tracking-tight text-on-surface md:text-display-lg">
                        Find a restaurant in Bangalore
                      </h1>
                      <p className="text-body-lg text-on-surface-variant">
                        Restaurants from the Zomato dataset (Bangalore only), ranked and explained by an AI model.
                      </p>
                    </div>
                    <StartState />
                  </div>
                )}
              </section>
            </div>
            </>
          )}
        </div>
      </main>
      <Footer />
    </div>
  )
}
