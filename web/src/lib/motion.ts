// GSAP setup. Every animation runs inside `withMotion`, so people who ask their system
// for reduced motion (and test runs, which have no media queries) get the final layout at once.
import { useGSAP } from '@gsap/react'
import gsap from 'gsap'
import { Flip } from 'gsap/Flip'

gsap.registerPlugin(useGSAP, Flip)

export const EASE = 'power3.out'

export function motionAllowed(): boolean {
  return typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: no-preference)').matches
}

/** Runs `setup` only when motion is welcome. useGSAP reverts what it made on cleanup. */
export function withMotion(setup: () => void): void {
  if (motionAllowed()) setup()
}

export { Flip, gsap, useGSAP }
