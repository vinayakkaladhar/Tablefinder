---
name: Tablefinder
colors:
  surface: '#151311'
  surface-dim: '#151311'
  surface-bright: '#3c3936'
  surface-container-lowest: '#100e0c'
  surface-container-low: '#1d1b19'
  surface-container: '#211f1d'
  surface-container-high: '#2c2927'
  surface-container-highest: '#373432'
  on-surface: '#e8e1dd'
  on-surface-variant: '#d6c4b0'
  inverse-surface: '#e8e1dd'
  inverse-on-surface: '#33302d'
  outline: '#9e8e7c'
  outline-variant: '#514536'
  surface-tint: '#ffb956'
  primary: '#ffc16c'
  on-primary: '#462b00'
  primary-container: '#e8a33d'
  on-primary-container: '#5f3c00'
  inverse-primary: '#835400'
  secondary: '#afd18c'
  on-secondary: '#1d3703'
  secondary-container: '#324e18'
  on-secondary-container: '#9ebf7c'
  tertiary: '#ffbcae'
  on-tertiary: '#650b00'
  tertiary-container: '#ff937d'
  on-tertiary-container: '#851905'
  error: '#ffb4ab'
  on-error: '#690005'
  error-container: '#93000a'
  on-error-container: '#ffdad6'
  primary-fixed: '#ffddb5'
  primary-fixed-dim: '#ffb956'
  on-primary-fixed: '#2a1800'
  on-primary-fixed-variant: '#643f00'
  secondary-fixed: '#caeea6'
  secondary-fixed-dim: '#afd18c'
  on-secondary-fixed: '#0d2000'
  on-secondary-fixed-variant: '#324e18'
  tertiary-fixed: '#ffdad3'
  tertiary-fixed-dim: '#ffb4a5'
  on-tertiary-fixed: '#3e0400'
  on-tertiary-fixed-variant: '#8a1c08'
  background: '#151311'
  on-background: '#e8e1dd'
  surface-variant: '#373432'
typography:
  display-lg:
    fontFamily: Playfair Display
    fontSize: 48px
    fontWeight: '600'
    lineHeight: 56px
    letterSpacing: -0.02em
  display-lg-mobile:
    fontFamily: Playfair Display
    fontSize: 32px
    fontWeight: '600'
    lineHeight: 40px
    letterSpacing: -0.01em
  headline-lg:
    fontFamily: Playfair Display
    fontSize: 36px
    fontWeight: '600'
    lineHeight: 44px
    letterSpacing: -0.01em
  headline-lg-mobile:
    fontFamily: Playfair Display
    fontSize: 28px
    fontWeight: '600'
    lineHeight: 36px
    letterSpacing: -0.01em
  headline-md:
    fontFamily: Playfair Display
    fontSize: 24px
    fontWeight: '600'
    lineHeight: 32px
  headline-sm:
    fontFamily: Playfair Display
    fontSize: 20px
    fontWeight: '600'
    lineHeight: 28px
  title-md:
    fontFamily: Inter
    fontSize: 16px
    fontWeight: '600'
    lineHeight: 24px
  body-lg:
    fontFamily: Inter
    fontSize: 16px
    fontWeight: '400'
    lineHeight: 26px
  body-md:
    fontFamily: Inter
    fontSize: 14px
    fontWeight: '400'
    lineHeight: 22px
  body-sm:
    fontFamily: Inter
    fontSize: 13px
    fontWeight: '400'
    lineHeight: 20px
  label-lg:
    fontFamily: Inter
    fontSize: 14px
    fontWeight: '500'
    lineHeight: 20px
    letterSpacing: 0.01em
  label-md:
    fontFamily: Inter
    fontSize: 12px
    fontWeight: '500'
    lineHeight: 16px
    letterSpacing: 0.04em
  label-sm:
    fontFamily: Inter
    fontSize: 11px
    fontWeight: '500'
    lineHeight: 14px
    letterSpacing: 0.06em
rounded:
  sm: 0.25rem
  DEFAULT: 0.5rem
  md: 0.75rem
  lg: 1rem
  xl: 1.5rem
  full: 9999px
spacing:
  gutter: 1.5rem
  margin: 1.5rem
  space-xs: 0.25rem
  space-sm: 0.5rem
  space-md: 1rem
  space-lg: 1.5rem
  space-xl: 2.5rem
---

## Brand & Style

Tablefinder is an upscale restaurant recommender designed for discerning diners seeking curated, memorable dining experiences. The interface evokes the atmosphere of an intimate, candlelit dining room—warm, inviting, premium, and restrained, never cold or overly technical.

This design system blends **Minimalism** with **Editorial Luxury**: generous breathing room, a disciplined dark-mode palette anchored in warm charcoals, and classic editorial serif typography paired with crisp, unobtrusive UI sans-serifs. Subtle culinary details—such as thin menu-style dividers, a restrained plate-and-cutlery emblem, and a soft amber candle-glow behind the page header—reinforce the hospitality experience without cluttering the interface.

## Colors

The palette is built on warm, low-glare dark surfaces rather than cool blacks, creating a comfortable, candlelit reading environment:

- **Backgrounds & Surfaces:** Use deep warm charcoal (`#141210`) for the primary page canvas and elevated warm charcoal (`#1E1B18`) for cards, panels, and modal surfaces. Separate surfaces with subtle 1px borders in `#2E2A26`.
- **Primary Accent (Saffron/Amber `#E8A33D`):** Reserved for primary actions, ranking badges, star ratings, active states, and the soft radial candle-glow behind the page header.
- **Secondary Accent (Olive-Herb Green `#7A9A5B`):** Used for "fit" highlight chips, dietary or ambiance match indicators, and positive confirmation states.
- **Tertiary / Error (Paprika Red `#C2452D`):** Reserved strictly for error states, validation messages, and destructive actions.
- **Typography:** Primary text uses warm off-white (`#F3ECE2`) for high-contrast legibility without harshness. Secondary metadata, captions, and muted labels use muted parchment (`#A89F92`).

## Typography

This design system pairs **Playfair Display** for editorial warmth with **Inter** for clean, legible interface controls:

- **Headings & Restaurant Names (`Playfair Display`):** Used for page titles, section headers, and restaurant names to evoke a classic printed menu. Apply `display-lg` and `headline-lg` on desktop, stepping down to `display-lg-mobile` and `headline-lg-mobile` on viewports under 768px.
- **UI & Body Copy (`Inter`):** Used for descriptions, reviews, filter controls, and metadata. `body-lg` and `body-md` provide comfortable reading with generous line heights.
- **Labels & Badges (`Inter`):** `label-md` and `label-sm` use subtle positive letter-spacing (`0.04em`–`0.06em`) for uppercase category tags, rank numbers, and fit chips.

## Layout & Spacing

The layout uses a **12-column fluid grid** constrained to a comfortable maximum reading width (1200px) on large displays, ensuring restaurant cards and editorial copy remain balanced and scannable.

- **Desktop (≥ 1024px):** 12-column grid with `24px` (`1.5rem`) gutters and `32px`–`48px` outer canvas margins. Restaurant recommendation cards typically span 4 or 6 columns.
- **Tablet (768px – 1023px):** 8-column grid with `24px` gutters and `24px` margins. Cards reflow to 2-up (4 columns each).
- **Mobile (< 768px):** 4-column grid with `16px` gutters and `16px`–`24px` margins. Cards stack in a single full-width column, and filter bars collapse into horizontal scrollable strips or a bottom sheet.

## Elevation & Depth

Depth is conveyed through a combination of **tonal surface layering**, **low-contrast 1px borders**, and **soft ambient shadows**:

- **Surface Hierarchy:** The base canvas (`#141210`) sits furthest back, while interactive cards and panels (`#1E1B18`) step forward, framed by crisp `1px` borders in `#2E2A26`.
- **Soft Shadows:** Elevated cards, dropdowns, and modals use diffused, low-opacity dark shadows (`0 8px 24px rgba(0, 0, 0, 0.35)`) to ground elements without harsh edges.
- **Candle-Glow Header:** A subtle, wide-radius radial gradient of saffron/amber (`#E8A33D` at ~8–12% opacity) sits behind the page header, creating atmospheric warmth without distracting from foreground text.
- **Menu-Style Dividers:** Use thin `1px` horizontal rules in `#2E2A26` to separate menu sections, tasting notes, and card metadata.

## Shapes

The shape language is **Rounded**, balancing editorial refinement with approachable, tactile warmth.

- **Cards & Panels:** Use `12px` to `16px` (`0.75rem` to `1rem`) border radius on restaurant cards, search panels, and modals.
- **Buttons & Inputs:** Use `8px` to `12px` (`0.5rem` to `0.75rem`) border radius for primary action buttons and text fields.
- **Chips & Badges:** Fit highlight chips and rank badges use full pill rounding (`9999px`) or `8px` soft corners to distinguish them from structural containers.

## Components

- **Buttons:**
  - *Primary:* Solid saffron/amber (`#E8A33D`) background with deep charcoal (`#141210`) text, `Inter` `label-lg` weight, and `10px`–`12px` rounded corners. Hover states gently brighten or add a subtle warm glow.
  - *Secondary / Ghost:* Transparent background with a `1px` `#2E2A26` border and warm off-white (`#F3ECE2`) text.
- **Restaurant Cards:**
  - `#1E1B18` surface, `1px` `#2E2A26` border, `16px` rounded corners, and soft ambient shadow.
  - Top-left rank badge or star rating in `#E8A33D`. Restaurant name in `Playfair Display` (`headline-md`), followed by a thin `#2E2A26` menu-style divider, cuisine/neighborhood metadata in `#A89F92`, and olive-herb (`#7A9A5B`) fit highlight chips.
- **Chips (Fit Highlights & Filters):**
  - Fit highlight chips use a translucent olive-herb tint (`#7A9A5B` at ~15% opacity) with `#7A9A5B` text and a `1px` `#7A9A5B` border at ~30% opacity.
  - Filter chips use `#1E1B18` with `#2E2A26` borders, transitioning to `#E8A33D` border/text when active.
- **Input Fields:**
  - `#141210` or `#1E1B18` fill, `1px` `#2E2A26` border, `10px`–`12px` radius, `#F3ECE2` input text, and `#A89F92` placeholder text. Focus states highlight the border in `#E8A33D`. Error states use `#C2452D` borders and helper text.
- **Lists & Dividers:**
  - Clean vertical lists separated by `1px` `#2E2A26` hairline dividers. Include a small, restrained plate-and-cutlery icon (`16px`–`20px`) in `#A89F92` or `#E8A33D` next to section headers or empty states.
- **Checkboxes & Radio Buttons:**
  - `18px` controls with `#2E2A26` borders on `#141210` backgrounds. Checked states fill with `#E8A33D` and a `#141210` checkmark/dot.