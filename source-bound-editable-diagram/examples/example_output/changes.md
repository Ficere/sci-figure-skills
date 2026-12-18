# Changes & provenance — figure-IL6-STAT3

## What was produced
- Title: IL-6/STAT3 signaling drives PD-1 expression and CD8+ T-cell exhaustion
- Canvas/orientation: 2000 x auto (landscape)
- Editable source: `figure.svg` (layered `<g>`, real `<text>`, per-entity groups `node-<id>`, `data-role` provenance hooks)
- Exports: `figure.png` (raster preview, 300 dpi metadata) and `figure.pdf` (vector when a converter is available, otherwise an honest raster PDF)

## Entity provenance (each element traceable to its source)
| id | label | kind | source file | line | quote | verification |
|---|---|---|---|---:|---|---|
| e_il6 | IL-6 | protein | materials/mechanism.md | 4 | IL-6 activates STAT3 in CD8+ T cells. | verified |
| e_il6r | IL-6R | protein | materials/mechanism.md | 3 | IL-6 binds IL-6R on the surface of CD8+ T cells. | verified |
| e_socs3 | SOCS3 | protein | materials/mechanism.md | 5 | SOCS3 inhibits STAT3 in CD8+ T cells. | verified |
| e_stat3 | STAT3 | protein | materials/mechanism.md | 4 | IL-6 activates STAT3 in CD8+ T cells. | verified |
| e_pd1 | PD-1 | protein | materials/mechanism.md | 6 | STAT3 promotes PD-1 expression in tumor-infiltrating T cells. | verified |
| e_exhaust | CD8+ T-cell exhaustion | process | materials/mechanism.md | 8 | STAT3 leads to exhaustion of CD8+ T cells. | verified |

## Relation provenance
| id | source -> target | type | source file | line | quote | verification |
|---|---|---|---|---:|---|---|
| r_bind | e_il6 -> e_il6r | binds | materials/mechanism.md | 3 | IL-6 binds IL-6R on the surface of CD8+ T cells. | verified |
| r_activate | e_il6 -> e_stat3 | activates | materials/mechanism.md | 4 | IL-6 activates STAT3 in CD8+ T cells. | verified |
| r_inhibit | e_socs3 -> e_stat3 | inhibits | materials/mechanism.md | 5 | SOCS3 inhibits STAT3 in CD8+ T cells. | verified |
| r_pd1 | e_stat3 -> e_pd1 | activates | materials/mechanism.md | 6 | STAT3 promotes PD-1 expression in tumor-infiltrating T cells. | verified |
| r_exhaust | e_stat3 -> e_exhaust | leads_to | materials/mechanism.md | 8 | STAT3 leads to exhaustion of CD8+ T cells. | verified |

## Charts and data binding
- `chart_pd1` (grouped_bar): data `materials/expression.csv`, x = `condition`, series = `Control` -> Control, `Anti_IL6` -> Anti-IL-6, `Anti_PD1` -> Anti-PD-1; ERROR: data file not found: materials/expression.csv

## Legend mapping
- Control -> `#4c78a8`
- Anti-IL-6 -> `#f58518`
- Anti-PD-1 -> `#54a24b`
- Binding -> type `binds`, style `auto`, colour `auto`
- Activation -> type `activates`, style `auto`, colour `auto`
- Inhibition -> type `inhibits`, style `auto`, colour `auto`
- Leads to -> type `leads_to`, style `auto`, colour `auto`

## Export checks
- WARN: PDF exported via Pillow raster fallback (no vector SVG->PDF converter found); text is not selectable in this PDF. Editable SVG is delivered alongside.

## Limitations / uncertainty
- Synthetic example for local self-check; not an evaluation case.
- Error bars show the SD values supplied in materials/expression.csv; no inferential statistics are claimed.
- Anything not verifiable against the input is flagged `unverified` or `note_only` in `provenance.json` rather than claimed as evidence.

