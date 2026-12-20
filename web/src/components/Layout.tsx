import { Icon } from './Icon'

export function Header() {
  return (
    <header data-anim="header" className="sticky top-0 z-40 w-full border-b border-outline-variant bg-surface/90 backdrop-blur">
      <div className="mx-auto flex w-full max-w-7xl items-center justify-between px-6 py-4 lg:px-8">
        <a href="/" className="flex items-center gap-2.5 font-serif text-headline-md font-semibold tracking-tight text-on-surface">
          <Icon name="restaurant" size={24} className="text-primary" />
          <span>Tablefinder</span>
        </a>
        <span className="hidden text-label-md text-outline sm:inline">Curated dining in Bangalore</span>
      </div>
    </header>
  )
}

export function Footer() {
  return (
    <footer className="mt-auto w-full border-t border-outline-variant bg-surface-container-low">
      <div className="mx-auto flex w-full max-w-7xl flex-col items-center justify-between gap-2 px-6 py-6 text-body-sm text-on-surface-variant md:flex-row lg:px-8">
        <p>Tablefinder · Curated dining in Bangalore</p>
        <p className="text-label-sm text-outline">
          Restaurant data from the Zomato Bangalore dataset · Ranked and explained by an AI model
        </p>
      </div>
    </footer>
  )
}
