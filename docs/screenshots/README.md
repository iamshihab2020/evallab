# Screenshot capture guide

The root `README.md` embeds five images from this folder. Until you drop the PNGs in, those
five spots render as broken images on GitHub — so capture these before pushing, or comment
out the `![...]` lines in the root README.

## Setup

1. Start both services (`uv run uvicorn src.main:app --reload` and `pnpm dev`).
2. Let the backend auto-seed, then run **two** runs on the same test set with the two
   contrasting seeded agents — e.g. "Code Reviewer v1 — Pedantic" and
   "Code Reviewer v2 — Pragmatic". You need two completed runs for shots 2 and 3 to have
   anything in them.
3. Use **light mode** (or pick one mode and stay in it — mixed light/dark screenshots look
   sloppy in a README).
4. Browser window ~1440 px wide. Capture the content area, not the whole desktop —
   no bookmarks bar, no OS chrome, no other tabs.
5. Save as PNG with the exact filenames below.

## The five shots

### `01-run-dashboard.png`

**Page:** `/runs/<id>` for a completed run.
**Must show:** the big pass-rate number, the KPI grid (Avg · Scored · Errored · Cost), the
"cases at a glance" dot grid, and the four-dimension strip. Scroll so the score distribution
and per-category breakdown are visible too if they fit — this is the hero image, so it should
look dense and instrumented.

### `02-run-comparison.png`

**Page:** `/compare` with two completed runs on the same test set selected.
**Must show:** the pass-rate delta at the top, both run stat cards (with the `v1` / `v2`
version badges visible — that's the prompt-versioning story in one glance), and enough of the
per-case diff table to see green improvements and red regressions side by side.
**Bonus:** click "Explain the difference" first so the LLM-written summary is in frame.

### `03-failure-clustering.png`

**Page:** `/runs/<id>`, scrolled to "Failure patterns".
**Must show:** at least two clusters with their theme + summary expanded. Pick a run with real
failures — the Pedantic code reviewer or the Mental Health set will give you low scores to
cluster. A screenshot showing one cluster called "Tone issues" undersells it; you want the
specific ones like "Hallucinated policy details".

### `04-calibration.png`

**Page:** `/runs/<id>/calibrate`.
**Must show:** the κ value with its interpretation band, percent agreement, and the full
5×5 confusion matrix. **Hand-score at least 8–10 cases first** — with fewer, κ is unstable or
`None` and the matrix is nearly empty, which makes the feature look broken rather than rigorous.
Deliberately disagree with the judge on 2–3 of them so the matrix has visible off-diagonal cells.

### `05-tokens-cost.png`

**Page:** `/runs/<id>`, plus the nav.
**Must show:** the Cost KPI cell (hover it so the token tooltip is visible if your capture tool
allows) **and** the quota-meter pill in the nav bar. If you can't get both in one frame, capture
the run header with the nav visible above it — the pill only renders once there's real spend
today, so run something first.

## Keeping the repo light

Compress before committing — these should be well under 500 KB each:

```bash
# any of these
pngquant --quality=65-85 docs/screenshots/*.png --ext .png --force
# or oxipng -o4 docs/screenshots/*.png
```

A README with five 3 MB screenshots is a slow README.
