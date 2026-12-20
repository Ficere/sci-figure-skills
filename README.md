# Scientific Figure Skills

Reusable Agent Skills for scientific figure editing and authoring. Each directory is a
self-contained Skill package (entry point `SKILL.md`, plus helper scripts and
reference checklists). The scripts only need Python 3 + Pillow (+ numpy for
pixel edits) and degrade gracefully where possible.

| Skill | Directory | Task |
|---|---|---|
| `relation-figure-arrow-relayout` | [`g02-relation-relayout`](g02-relation-relayout) | Correct wrong/reversed arrows in relation diagrams and re-layout (portrait/landscape); deterministic layered layout → PNG/SVG; `figure.png` + `changes.md` |
| `figure-local-edit-version-guard` | [`g03-local-edit`](g03-local-edit) | Local image edits (recolour / text / paste / region replace) on a specified base version with pixel-level protection, before/after comparison and an append-only round ledger |
| `apparatus-route-diagram` | [`apparatus-route-diagram`](apparatus-route-diagram) | Experimental apparatus / technical-route diagrams from source materials: canonical model with file#line provenance → deterministic band/lane layout → layered editable SVG + PNG + PDF + `changes.md`/`result.json`; legend & data-encoding consistency; evidence-quote validation |
| `mechanism-pathway-diagram` | [`mechanism-pathway-diagram`](mechanism-pathway-diagram) | Biological mechanism / pathway diagrams: compartments (extracellular→membrane→cytoplasm→nucleus), gene-italic vs protein naming, interaction semantics (activation, inhibition T-bar, P/Ub marks, binding, transport, expression, feedback) with evidence levels, layered editable SVG + PNG + PDF, content_map/compliance_checks result fields |
| `figure-text-correction-bilingual-typesetting` | [`g04-text-localize`](g04-text-localize) | Correct labels/units/symbols and typeset long or Chinese–English bilingual labels (wrap, shrink, fit) with per-label verification in `labels_check.json` |
| `curve-image-digitizer` | [`g05-curve-digitize`](g05-curve-digitize) | Curve-image data recovery + editable redraw: calibrate linear/log/height-fraction axes from a PNG/JPG curve plot + meta.json, separate series by colour, extract line points / scatter markers / vertical bars (grouped or stacked), and emit `data.csv` (`series,x,y`), editable `figure.svg` (`<text>` labels + vector data objects, no embedded raster), `digitize_report.json` and `result.json` |
| `research-figure-reading` | [`research-reading-02-figure-parsing`](research-reading-02-figure-parsing) | Research Reading 02: parse supplied figures and literal source tables — figure types (photo/schematic/plot/spectrum/micrograph), axis scale/ticks/units (stated vs not stated), legend/series/points/error bars/features, pixel↔value calibration (linear/log), verbatim table fidelity, typed claims (direct_read/inferred/cannot_determine), unprovided figures listed as gaps only |

| `scientific-artwork-export-preflight` | [`s06-export-preflight`](s06-export-preflight) | Export matplotlib artwork per requirements to TIFF/PDF/EPS and preflight the real file (size/DPI/colour/compression/font embed/transparency/line width/file size/legibility); `preflight.json` + `result.json` |
| `battery-charge-discharge-cycling-plot` | [`s02-battery-cycling`](s02-battery-cycling) | Battery cycling figures from CSV + JSON config: charge/discharge step recognition, specific-capacity unit conversion, cycle numbering, retention baseline, CE definition, missing-data handling; `figure.svg` + `result.json` |
| `xrd-figure-audit-repair` | [`s01-xrd-figure-fix`](s01-xrd-figure-fix) | Audit and repair two-panel XRD figure packages against `data.json` (peak labels/hkl, PDF card numbers, sample names, legend colours), never touching curve geometry; `figure.svg` + re-exported `figure.png` + `issues.json` |

Each package includes a `SUBMISSION.md` (好任务/好作品/好效果), a synthetic
`scripts/selfcheck.py` end-to-end test, and `reference/quality_checklist.md`.
No test-case answers are included; every label, relation and edit is supplied
by the runtime case input.
