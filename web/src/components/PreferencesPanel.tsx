import { useMemo, useRef } from 'react'
import {
  MAX_CUISINES,
  MAX_NOTES_CHARS,
  budgetLabel,
  cuisineLabel,
  locationLabel,
  type Preferences,
} from '../lib/format'
import type { BudgetTier, Meta } from '../lib/types'
import { Combobox } from './Combobox'
import { Icon } from './Icon'
import { Flip, motionAllowed, useGSAP } from '../lib/motion'

interface Props {
  meta: Meta
  prefs: Preferences
  onChange: (next: Preferences) => void
  onSubmit: () => void
  onReset: () => void
  busy: boolean
}

export function PreferencesPanel({ meta, prefs, onChange, onSubmit, onReset, busy }: Props) {
  const set = <K extends keyof Preferences>(key: K, value: Preferences[K]) => onChange({ ...prefs, [key]: value })

  const locationOptions = useMemo(
    () => meta.locations.map((l) => ({ value: l.name, label: locationLabel(l) })),
    [meta.locations],
  )
  const cuisineOptions = useMemo(
    () => meta.cuisines.map((c) => ({ value: c.name, label: cuisineLabel(c.name) })),
    [meta.cuisines],
  )
  const budgets: (BudgetTier | null)[] = [null, ...meta.budgets.map((b) => b.value)]

  // The amber highlight glides from the old budget option to the new one (GSAP Flip).
  const budgetFlip = useRef<Flip.FlipState | null>(null)
  const chooseBudget = (b: BudgetTier | null) => {
    if (motionAllowed()) budgetFlip.current = Flip.getState('[data-flip-id="budget-indicator"]')
    set('budget', b)
  }
  useGSAP(
    () => {
      const state = budgetFlip.current
      budgetFlip.current = null
      if (state) Flip.from(state, { targets: '[data-flip-id="budget-indicator"]', duration: 0.35, ease: 'power2.inOut' })
    },
    { dependencies: [prefs.budget] },
  )

  return (
    <form
      className="card p-6"
      aria-label="Your preferences"
      onSubmit={(e) => {
        e.preventDefault()
        if (prefs.location && !busy) onSubmit()
      }}
    >
      <div className="flex items-center gap-2 border-b border-outline-variant pb-4">
        <Icon name="tune" className="text-primary" />
        <h2 className="font-serif text-headline-sm font-semibold text-on-surface">Your preferences</h2>
      </div>

      <div className="mt-5 space-y-5">
        <Combobox
          label={
            <>
              <Icon name="location_on" size={16} />
              Location
            </>
          }
          options={locationOptions}
          placeholder="Choose a location"
          value={prefs.location}
          onChange={(v) => set('location', v as string | null)}
          helper="Bangalore localities, with the number of restaurants."
        />

        <div className="border-t border-outline-variant/60 pt-5">
        <fieldset className="space-y-2">
          <legend className="field-label mb-2">
            <Icon name="payments" size={16} />
            Budget (for two)
          </legend>
          <div role="radiogroup" aria-label="Budget (for two)" className="grid grid-cols-2 gap-2">
            {budgets.map((b) => {
              const option = meta.budgets.find((o) => o.value === b) ?? null
              const [name, range] = budgetLabel(option).split(' · ')
              const checked = prefs.budget === b
              return (
                <button
                  key={b ?? 'any'}
                  type="button"
                  role="radio"
                  aria-checked={checked}
                  aria-label={budgetLabel(option)}
                  onClick={() => chooseBudget(b)}
                  className={`relative flex flex-col rounded-xl border px-3 py-2 text-left transition-colors ${
                    checked
                      ? 'border-transparent text-primary'
                      : 'border-outline-variant text-on-surface-variant hover:border-outline'
                  }`}
                >
                  {checked && (
                    <span
                      data-flip-id="budget-indicator"
                      aria-hidden="true"
                      className="pointer-events-none absolute -inset-px rounded-xl border border-primary-container bg-primary-container/10"
                    />
                  )}
                  <span className="relative text-label-lg">{name}</span>
                  <span className={`relative text-label-sm ${checked ? 'text-primary/80' : 'text-outline'}`}>
                    {range ?? 'No limit'}
                  </span>
                </button>
              )
            })}
          </div>
        </fieldset>
        </div>

        <div className="border-t border-outline-variant/60 pt-5">
          <Combobox
            multiple
            max={MAX_CUISINES}
            label={
              <>
                <Icon name="local_dining" size={16} />
                Cuisines
              </>
            }
            options={cuisineOptions}
            placeholder="Any cuisine"
            value={prefs.cuisines}
            onChange={(v) => set('cuisines', v as string[])}
          />
        </div>

        <div className="border-t border-outline-variant/60 pt-5">
        <fieldset className="space-y-2">
          <legend className="field-label mb-2">
            <Icon name="storefront" size={16} />
            Listing type
          </legend>
          <div className="flex flex-wrap gap-2">
            {meta.listingTypes.map((t) => {
              const on = prefs.listingTypes.includes(t.name)
              return (
                <button
                  key={t.name}
                  type="button"
                  aria-pressed={on}
                  onClick={() =>
                    set(
                      'listingTypes',
                      on ? prefs.listingTypes.filter((x) => x !== t.name) : [...prefs.listingTypes, t.name],
                    )
                  }
                  className={`rounded-full border px-3 py-1 text-label-md transition-colors ${
                    on
                      ? 'border-primary-container bg-primary-container/10 text-primary'
                      : 'border-outline-variant bg-surface-container-low text-on-surface-variant hover:border-outline'
                  }`}
                >
                  {t.name}
                </button>
              )
            })}
          </div>
          <p className="text-body-sm text-outline">Any one of your choices must match. None means any.</p>
        </fieldset>
        </div>

        <div className="space-y-2 border-t border-outline-variant/60 pt-5">
          <div className="flex items-center justify-between">
            <label htmlFor="min-rating" className="field-label">
              <Icon name="star" size={16} />
              Minimum rating
            </label>
            <span className="text-label-lg text-primary">
              {prefs.minRating > 0 ? `${prefs.minRating.toFixed(1)}+ ★` : 'Any'}
            </span>
          </div>
          <input
            id="min-rating"
            type="range"
            min={0}
            max={5}
            step={0.5}
            value={prefs.minRating}
            onChange={(e) => set('minRating', Number(e.target.value))}
            className="h-11 w-full cursor-pointer accent-primary-container"
          />
        </div>

        <div className="space-y-2 border-t border-outline-variant/60 pt-5">
          <label htmlFor="notes" className="field-label">
            <Icon name="edit_note" size={16} />
            Anything else?
          </label>
          <textarea
            id="notes"
            rows={3}
            maxLength={MAX_NOTES_CHARS} // UI-13: typing stops at the limit
            placeholder="e.g. family-friendly, quick service, good for a date"
            value={prefs.notes}
            onChange={(e) => set('notes', e.target.value)}
            className="field resize-none"
          />
          <p className="text-right text-label-sm text-outline" aria-live="polite">
            {prefs.notes.length} / {MAX_NOTES_CHARS}
          </p>
        </div>
      </div>

      <div className="mt-6 flex flex-wrap items-center gap-3 border-t border-outline-variant pt-5">
        <button
          type="submit"
          disabled={busy || !prefs.location} // UI-03, UI-04
          className="flex min-h-11 flex-[1_1_12rem] items-center justify-center gap-2 rounded-xl bg-primary-container px-4 py-2.5 text-label-lg font-medium text-on-primary-fixed transition-all hover:brightness-110 active:scale-95 disabled:cursor-not-allowed disabled:opacity-50 disabled:active:scale-100"
        >
          {busy && <span className="h-4 w-4 animate-spin rounded-full border-2 border-on-primary-fixed/30 border-t-on-primary-fixed" />}
          {busy ? 'Finding places…' : 'Get recommendations'}
        </button>
        <button
          type="button"
          onClick={onReset}
          disabled={busy}
          className="min-h-11 rounded-xl border border-outline-variant px-4 py-2.5 text-label-lg text-on-surface transition-colors hover:bg-surface-container-high active:scale-95 disabled:opacity-50"
        >
          Reset
        </button>
      </div>
      {!prefs.location && <p className="mt-3 text-body-sm text-outline">Choose a location to start.</p>}
    </form>
  )
}
