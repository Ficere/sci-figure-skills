# Scientific Figure Skills

Four reusable Agent Skills for scientific figure editing and authoring. Each directory is a
self-contained Skill package (entry point `SKILL.md`, plus helper scripts and
reference checklists). The scripts only need Python 3 + Pillow (+ numpy for
pixel edits) and degrade gracefully where possible.

| Skill | Directory | Task |
|---|---|---|
| `relation-figure-arrow-relayout` | [`g02-relation-relayout`](g02-relation-relayout) | Correct wrong/reversed arrows in relation diagrams and re-layout (portrait/landscape); deterministic layered layout → PNG/SVG; `figure.png` + `changes.md` |
| `figure-local-edit-version-guard` | [`g03-local-edit`](g03-local-edit) | Local image edits (recolour / text / paste / region replace) on a specified base version with pixel-level protection, before/after comparison and an append-only round ledger |
| `apparatus-route-diagram` | [`apparatus-route-diagram`](apparatus-route-diagram) | Experimental apparatus / technical-route diagrams from source materials: canonical model with file#line provenance → deterministic band/lane layout → layered editable SVG + PNG + PDF + `changes.md`/`result.json`; legend & data-encoding consistency; evidence-quote validation |
| `figure-text-correction-bilingual-typesetting` | [`g04-text-localize`](g04-text-localize) | Correct labels/units/symbols and typeset long or Chinese–English bilingual labels (wrap, shrink, fit) with per-label verification in `labels_check.json` |

Each package includes a `SUBMISSION.md` (好任务/好作品/好效果), a synthetic
`scripts/selfcheck.py` end-to-end test, and `reference/quality_checklist.md`.
No test-case answers are included; every label, relation and edit is supplied
by the runtime case input.
