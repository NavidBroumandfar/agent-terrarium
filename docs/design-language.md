# Agent Terrarium design language

Revised 2026-07-08 — bigger, calmer, more professional. This is an
operator's command deck viewed daily on a real screen, not a dense admin
panel. Generous type, clear hierarchy, breathing room. Binding for the
console, the Terra Deck, and every website-department proposal.

## Type — generous, never cramped
Base **16px**. Scale (px): 13 (meta/labels only), 15 (secondary), **16
(body)**, 19 (card titles), 24 (section headings), 32 (page titles), 44
(hero stat numbers). Line-height 1.6 for body. **Nothing below 13px, ever.**
Tabular-nums on every number (clocks, counts, money, durations). Section
labels: 13px, uppercase, 0.08em tracking, muted.

## Palette
- Canvas `#0d0f14`, surface `#12141c`, raised `#171a24`, hover `#1c2030`,
  line `#242938`.
- Text `#e6e9f0` (brighter than before); secondary `#9aa3b8`; muted
  `#6b7385`. Never gray-on-color.
- One accent: `#5a9bff` (slightly brighter). Semantic only: ok `#4ade80`,
  warn `#fbbf24`, err `#f87171`. No decorative gradients.

## Space & shape — room to breathe
- 8px rhythm. Card padding **20–24**. Section gaps **32–40**. Page margin
  **32** desktop, 16 mobile.
- Radius: 10 (inputs/chips), 14 (cards/panels). One border weight (1px,
  `line`). Elevation by background step, never shadows. Never nest cards.
- Max content width 1180px, centered.

## Motion
- 140–220ms, `cubic-bezier(.2,.8,.2,1)`. Transitions on opacity, transform,
  border-color, background only. Nothing animates on load except data
  arriving. Respect `prefers-reduced-motion`.

## Interaction
- Every interactive element: hover (border/background shift) + visible
  focus ring (accent, 2px, 2px offset). Hit targets ≥ 40px on touch.
- Buttons: one primary per view, filled; the rest quiet (border only).
- Empty states say what will appear and when — never blank boxes.

## Responsive — the phone matters
- Single fluid column under 720px: sidebar collapses to a top bar, grids
  become one column, hero tiles wrap 2-up, type holds its size (never
  shrink below the scale). Tap targets ≥ 44px. Test at 390px wide.

## Memory graph — Obsidian-grade
- Node radius scales by degree (connections); labels always legible (≥13px),
  fade only for distant/dimmed nodes. Hover a node → highlight its
  neighborhood, dim the rest. Color strictly by type (legend). Gentle
  physics that settles into readable clusters, not a scattered mess. Pan +
  zoom. It should read like an Obsidian vault graph — inviting, navigable.

## Anti-patterns (reject on sight)
Cramped 11–12px body text; gradient-hero slop; emoji as UI; more than one
accent hue; centered long-form text; drop shadows on dark UI; nested cards;
animated borders; default `ease`; a graph that looks like scattered dust.
