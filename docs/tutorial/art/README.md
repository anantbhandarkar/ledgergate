# Tutorial pictures

Each picture comes from one brief in `briefs.tsv` plus the shared `style.txt`.

- Codex set (used on the page): `gen-codex.sh <slot>` runs `codex exec` with model gpt-6-luna at effort max.
- Gemini set (comparison section only): the same brief and style, typed into gemini.google.com image mode.

Images were resized to WebP (1280 px for the page, 480 px for the comparison) with metadata removed.

## Labelled diagrams

The diagrams in `img/d/` come from `diagrams.tsv` plus `diagram-style.txt`.

- `gen-diagram.sh <slot> wide|tall` runs `codex exec` (gpt-6-luna, effort max) and saves `diagrams/<slot>-<orient>.png`.
- Wide is 3:2 for big screens. Tall is 2:3 for phones (below 700 px).
- Every label is an exact phrase in the brief. Each result was read by eye: spelling, and arrows against `TRANSITIONS` in `src/ledgergate/payments.py`.
- Two briefs were sharpened and redrawn: the ACH return arrow and the outbox crash.
- Converted with `cwebp -q 80` to 1200x800 (wide) and 800x1200 (tall).
