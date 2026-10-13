# Asset sourcing manifest

Every image slot on the site, what fills it now, and what to put there instead
if you want photography.

---

## A note on the Unsplash URLs you asked for

I have not written direct `images.unsplash.com/photo-<id>` URLs into this file.
A CDN URL is only valid if the photo ID is real, and I cannot verify an ID
without fetching it — an invented one 404s silently and you would find out when
a client opened the page. What follows instead is, for every slot: the exact
search that finds the right frame, the art direction, and a generation prompt.
Both routes get you a real file in under a minute, and neither can rot.

---

## 1 · What is already in place

Six frames captured from the running application at 1440 × 900, 2× device pixel
ratio, downscaled to 1920px and encoded as WebP at quality 80.

| File | Slot | Used on | Size |
|---|---|---|---|
| `img/working-files.webp` | Chapter 01 · M7 ingest | index, specs | 63 KB |
| `img/bank.webp` | Chapter 02 · M4 reconciliation | index, specs | 61 KB |
| `img/three-way.webp` | Chapter 03 · M6 procurement | index, archive | 50 KB |
| `img/journals.webp` | Chapter 04 · M8 analytics | index, specs | 54 KB |
| `img/compilation.webp` | Pinned slide · human in the loop | index, specs, archive | 51 KB |
| `img/tax.webp` | Chapter · M5 tax | specs, archive | 66 KB |

Regenerate them after a UI change:

```bash
cd desktop && npx vite --port 5199        # the harness
# then, per screen, at 2x:
chrome --headless --window-size=1440,900 --force-device-scale-factor=2 \
  --screenshot=bank.png "http://localhost:5199/harness.html?screen=bank&theme=light"
```

They are deliberately the *product*, not stock photography of people at
laptops. A compilation engine has no building to photograph, and a client
evaluating audit software wants to see the software.

---

## 2 · Photography slots, if you want them

Four places where a real photograph would earn its keep. All are currently
either absent or filled by a screenshot; none is required for the site to work.

### `img/hero-plate.webp` — optional hero backdrop
- **Ratio / size**: 16:9 · 2400 × 1350
- **Where**: behind the opening headline on `index.html`, at ~12% opacity
- **Art direction**: A ledger book photographed almost flat, raking light from
  the left so the ruled columns catch and the page curls into shadow. Warm
  paper against near-black. No hands, no laptop, no coffee cup. The subject is
  the ruling, not the desk.
- **Unsplash search**: `accounting ledger macro`, `ruled paper raking light`,
  `old ledger book columns` — filter to landscape, then to a frame where the
  rules run left-to-right, not diagonally.
- **Generation prompt**:
  > Extreme close-up of an antique accounting ledger page, hand-ruled columns in
  > faded ink, raking side light from the left, deep shadow falling off to
  > near-black on the right, warm ivory paper, shallow depth of field, no hands,
  > no props, editorial product photography, Hasselblad, 90mm, f/4 — 16:9

### `img/paper-texture.webp` — the paper band ground
- **Ratio / size**: 3:2 · 1800 × 1200, tileable if possible
- **Where**: the light "document" bands, as a very faint multiply layer
- **Art direction**: Uncoated paper at grazing angle. Fibre visible, no print,
  no fold, no stain. It must read as *stock*, not as *a photograph of paper*.
- **Unsplash search**: `uncoated paper texture`, `cotton rag paper macro`
- **Generation prompt**:
  > Flat scan of uncoated cotton rag paper, warm ivory, visible fibre and subtle
  > laid lines, evenly lit, no shadows, no print, no creases, seamless texture,
  > 1800x1200 — 3:2

### `img/team-01.webp` — practitioner portrait
- **Ratio / size**: 4:5 · 1200 × 1500
- **Where**: reserved for a future case-study or about section
- **Art direction**: A chartered accountant at a desk in Karachi or Lahore,
  mid-thirties to fifties, shot from slightly below eye level, window light,
  papers in front of them rather than a laptop. Not smiling at camera. The
  register is *professional trust*, not *startup energy*.
- **Unsplash search**: `accountant desk documents window light`,
  `professional office south asia` — avoid anything with a headset or a
  whiteboard.
- **Generation prompt**:
  > Environmental portrait of a chartered accountant at a wooden desk, soft
  > north-facing window light, printed ledgers and a fountain pen in frame,
  > shallow depth of field, muted warm palette, looking off-camera, documentary
  > editorial style, 85mm, f/2 — 4:5

### `img/office-01.webp` — practice interior
- **Ratio / size**: 21:9 · 2400 × 1030
- **Where**: a full-bleed band break, if you add one
- **Art direction**: A small audit practice: shelves of bound files, an office
  chair pushed back, late afternoon light. Empty of people — the room should
  read as *between* two working days.
- **Unsplash search**: `archive shelves files office`, `law office bound
  volumes` — landscape, and prefer frames with strong horizontal shelving.
- **Generation prompt**:
  > Interior of a small accountancy practice, floor-to-ceiling shelves of bound
  > audit files, warm late-afternoon light through a shuttered window, empty
  > chair, dust in the air, muted greens and paper tones, architectural
  > photography, tilt-shift, 24mm — 21:9

---

## 3 · Colour grade

Whatever you source, grade it to the site's palette or it will sit on the page
like a sticker:

| | |
|---|---|
| Desaturate | to roughly 15–20% of original saturation |
| Shadows | lift toward `#0e1211` (the instrument ground), never pure black |
| Highlights | pull toward `#f4f1ea` (the paper), never pure white |
| Contrast | +8 to +12, then a slight S-curve |
| Grain | none — the page already lays 3.5% grain over everything |

The screenshots in `img/` are already treated this way by CSS
(`filter: grayscale(1) contrast(1.05) brightness(0.42)` inside the accordion),
so a photograph dropped into the same slot needs no further work.

---

## 4 · Formats

- **WebP, quality 80** for photographs and screenshots. AVIF is smaller but
  older Safari still trips on it and this audience is not on the latest
  anything.
- **Inline SVG** for diagrams — the traceability figure on the landing page is
  SVG so its type stays crisp at 4K and its colours follow the theme tokens.
- Always ship `width` and `height` attributes. Every `<img>` on the site has
  them, which is why nothing shifts as the page loads.
