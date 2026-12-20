// Material Symbols (loaded in index.html), as in the Stitch design. Decorative only.
// index.html loads only the icons in use: add a new name to its icon_names list.
export function Icon({ name, size = 20, className = '' }: { name: string; size?: number; className?: string }) {
  return (
    <span
      aria-hidden="true"
      className={`material-symbols-outlined ${className}`}
      style={{ fontSize: size, width: size, height: size }}
    >
      {name}
    </span>
  )
}
