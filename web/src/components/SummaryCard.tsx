import { Icon } from './Icon'

export function SummaryCard({ summary }: { summary: string }) {
  return (
    <section className="card p-5" aria-label="In short">
      <div className="mb-2.5 flex items-center justify-between gap-4">
        <div className="flex items-center gap-2">
          <Icon name="auto_awesome" size={18} className="text-primary" />
          <h2 className="text-title-md font-semibold text-on-surface">In short</h2>
        </div>
        <span className="rounded-full border border-outline-variant bg-surface-container-high px-2.5 py-0.5 text-label-sm text-on-surface-variant">
          AI-generated
        </span>
      </div>
      <p className="text-body-md leading-relaxed text-on-surface-variant">{summary}</p>
    </section>
  )
}
