# Screenshot capture guide

The root `README.md` has five image slots that point at this folder. They are commented out
until the PNGs exist, so GitHub doesn't show five broken images. Capture the files below,
then remove the comment wrapper in the README.

## Setup

1. Start both services (`uv run uvicorn src.main:app --reload --port 8080` and `pnpm dev`).
2. Let the backend seed itself, then start two runs on the same test set with the two
   contrasting seeded agents, for example "Code Reviewer v1 (Pedantic)" and
   "Code Reviewer v2 (Pragmatic)". Shots 2 and 3 are empty without two completed runs.
3. Pick one theme and stay in it. Light reads better on GitHub's white page, and a README
   that mixes light and dark screenshots looks careless.
4. Use a browser window about 1440 px wide. Capture the page content only: no bookmarks bar,
   no OS chrome, no other tabs.
5. Let the page settle before you capture. Figures count up and bars slide in when a page
   first appears, so a shot taken in the first second shows the wrong numbers.
6. Save as PNG with the exact filenames below.

## The five shots

### `01-run-dashboard.png`

Page: `/runs/<id>` for a completed run.

It should show the large pass rate, the four figures beside it (average, scored, errored,
cost), the "Cases at a glance" grid, and the four-dimension strip. If the score distribution
and the per-category table fit in the frame, include them. This is the first image a reader
sees, so the more of the run it shows, the better.

### `02-run-comparison.png`

Page: `/compare` with two completed runs on the same test set selected.

It should show the pass-rate delta with its sign-test verdict, both run cards with their
`v1` and `v2` version badges, and enough of the per-case table to see cases that improved
(blue) next to cases that regressed (vermilion). If you click "Explain the difference"
first, the LLM-written summary is in the frame too.

### `03-failure-clustering.png`

Page: `/runs/<id>`, scrolled to "Failure patterns".

It should show at least two clusters with their theme and summary open. Pick a run with real
failures: the Pedantic code reviewer or the Mental Health set both score low enough to
cluster. A specific cluster such as "Hallucinated policy details" shows the feature better
than a single vague one called "Tone issues".

### `04-calibration.png`

Page: `/runs/<id>/calibrate`.

It should show weighted κ with its interval, exact agreement, and the full 5×5 confusion
matrix. Score at least 8 to 10 cases by hand first. With fewer, κ is unstable or missing and
the matrix is nearly empty, so the page looks broken. Disagree with the judge on two or
three cases so some cells off the diagonal are filled.

### `05-tokens-cost.png`

Page: `/runs/<id>`, with the nav in the frame.

It should show the Cost figure and the quota pill in the nav bar. Hover the Cost figure so
its token tooltip is visible, if your capture tool allows it. The pill only appears once
there has been real spend today, so start a run first.

## Keeping the repo light

Compress the files before committing. Each should end up well under 500 KB.

```bash
# any of these
pngquant --quality=65-85 docs/screenshots/*.png --ext .png --force
# or oxipng -o4 docs/screenshots/*.png
```
