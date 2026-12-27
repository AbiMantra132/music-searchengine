# DESIGN.md: Stanza

## Design Read
Reading this as: contemporary minimalist music lyric search engine, in a Swiss-inspired precision style with restrained cobalt accent and full light/dark support, dial ENERGY 2 / RHYTHM 2 / MOTION 2.

## Design Philosophy
Simple by function. Distinctive by design. Every element supports song discovery, improves usability, or reinforces Stanza's quiet product identity without marketing filler.

## Brand Identity
- **Name:** Stanza (inspired by verse/stanza structure in lyrics).
- **Geometric Brand Mark:** Three staggered horizontal verse lines forming an abstract rhythmic "S" cadence in `currentColor`, paired with one geometric discovery mark in `--accent`. Recognizable at 16px and functional in pure monochrome.
- **Wordmark:** `Stanza` in `Manrope` (700, `-0.03em` tracking).

## Typography
- **Single Family:** `Manrope` (`400, 500, 600, 700`), loaded non-blocking via `preload` with `system-ui, -apple-system, sans-serif` fallback.
- **Scale & Proportions:** Restrained hero heading (`clamp(1.85rem, 3.6vw, 2.55rem)`), `15px` UI body, `15.5px` lyric reader (`line-height: 1.85`, `max-width: 60ch`), tabular numerals (`font-variant-numeric: tabular-nums`) for counts, timings, and chart stats.

## Color System (Light Theme Only, Warm Gold Accent #FFE6A7, Verified WCAG AA)
- `--bg: #FAFAF8`
- `--surface: #FFFFFF`
- `--surface-secondary: #F3F4F6`
- `--text-primary: #191A1D` (16.65:1 on bg, 17.40:1 on surface)
- `--text-secondary: #64676F` (5.41:1 on bg, 5.66:1 on surface)
- `--text-muted: #6E717A` (4.67:1 on bg, 4.88:1 on surface; `#90939B` reserved for non-text icons)
- `--accent: #FFE6A7` (paired with `#191A1D` ink = 14.19:1 for primary button, active filter tab, headline highlight, and lyric match marks)
- `--accent-hover: #F5D684` (with `#191A1D` ink = 12.29:1)
- `--accent-ink: #7A5400` (accessible warm amber ink for text links, artist emphasis, and focus indicators = 6.49:1 on bg, 6.78:1 on surface)
- `--accent-bar: #9C6D00` (IR relevance bar fill = 4.15:1 on secondary surface)
- `--border: #E5E7EB`
- **Flat & Light-Only Overrides:** Fixed white/light theme per explicit owner preference; zero drop shadows across the interface; calm neutral search bar border (`#E5E7EB` / `#D1D5DB`).

## Spacing, Radius & Motion Tokens
- **Radii:** `14px` primary search bar, `10px` buttons/panels, `8px` chips/filters, `4px` inline highlight marks.
- **Motion (Dial 2, `prefers-reduced-motion` compliant):** `150ms` hover/press feedback, `200ms` component/theme transitions, `340ms` subtle initial page entrance, lightweight skeleton loading shimmer, and staggered subtle result appearance.
- **Keyboard Shortcuts:** `/` focuses the search input when not typing in a field; `Escape` blurs the search input.
