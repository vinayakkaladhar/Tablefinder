import { Icon } from './Icon'

type Tone = 'info' | 'warning' | 'error'

const TONES: Record<Tone, { box: string; title: string; icon: string }> = {
  info: { box: 'bg-surface-container-high/60 border-outline-variant', title: 'text-on-surface', icon: 'info' },
  warning: { box: 'bg-primary-container/10 border-primary-container/30', title: 'text-primary', icon: 'info' },
  error: { box: 'bg-paprika/10 border-paprika/40', title: 'text-error', icon: 'error' },
}

/** A soft, bordered notice strip, as in the Stitch design. */
export function Notice({
  tone,
  title,
  children,
}: {
  tone: Tone
  title: React.ReactNode
  children?: React.ReactNode
}) {
  const t = TONES[tone]
  return (
    <div role={tone === 'error' ? 'alert' : 'status'} className={`flex items-start gap-3 rounded-xl border p-4 ${t.box}`}>
      <Icon name={t.icon} className={`mt-0.5 ${t.title}`} />
      <div className="min-w-0 space-y-1.5">
        <p className={`text-label-lg ${t.title}`}>{title}</p>
        {children && <div className="text-body-sm text-on-surface-variant">{children}</div>}
      </div>
    </div>
  )
}
