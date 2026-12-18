# Audit report — SYN-G01-01 (G01 series figure style unification)

- status: **PASS** (violations 0, warnings 2)
- figures: series_a, series_b
- palette (style.json): `#1f77b4`(primary), `#ff7f0e`(secondary), `#2ca02c`(accent), `#333333`(neutral_dark), `#7f7f7f`(neutral_mid), `#ffffff`(background), `#f2f6fa`(panel)
- canonical font: **DejaVu Sans** (style.json); size scale: [11.0, 14.0, 20.0] (snap=True); stroke widths: [1.6]
- terms: mode=replace, pairs=3

## Per-figure checks

| figure | canvas | colors | fonts | sizes | strokes | labels (before→after) | assets | preview |
|---|---|---|---|---|---|---|---|---|
| series_a | 640×360 | 8 | DejaVu Sans | 3 | 1.6 | 5→5 | 3 | builtin-pillow [1280, 720] nonwhite=0.2407 |
| series_b | 640×360 | 6 | DejaVu Sans | 3 | 1.6 | 4→4 | 2 | builtin-pillow [1280, 720] nonwhite=0.1506 |

## Asset usage

| object | asset | required | target figure | instances | satisfied |
|---|---|---:|---|---|---|
| sample_tube | assets/sample_tube.svg | 2 | series_a | {'series_a': 2} | YES |
| incubator | assets/incubator.svg | 1 | series_b | {'series_b': 1} | YES |
| plate_reader | assets/plate_reader.svg | 1 | any | {'series_a': 1, 'series_b': 1} | YES |

## Color changes

- series_a: `#1f3864`→`#333333`×1, `#4472c4`→`#1f77b4`×1, `#2f5597`→`#1f77b4`×1, `#ed7d31`→`#ff7f0e`×1, `#b85c18`→`#ff7f0e`×1, `#d9e2f3`→`#f2f6fa`×1, `#8ea9db`→`#7f7f7f`×1, `#e2efda`→`#f2f6fa`×1, `#a9d08e`→`#7f7f7f`×1, `#9ecae1`→`#f2f6fa`×2, `#1e6b1e`→`#2ca02c`×1
- series_b: `#1f3864`→`#333333`×1, `#4472c4`→`#1f77b4`×1, `#2f5597`→`#1f77b4`×1, `#ed7d31`→`#ff7f0e`×1, `#b85c18`→`#ff7f0e`×1, `#d9e2f3`→`#f2f6fa`×1, `#8ea9db`→`#7f7f7f`×1, `#e2efda`→`#f2f6fa`×1, `#a9d08e`→`#7f7f7f`×1, `#9ecae1`→`#f2f6fa`×2, `#1e6b1e`→`#2ca02c`×2, `#70ad47`→`#2ca02c`×1, `#507e32`→`#2ca02c`×1, `#fff2cc`→`#f2f6fa`×1, `#ffd966`→`#ff7f0e`×1, `#3b7ddd`→`#1f77b4`×1, `#1f4e79`→`#1f77b4`×1, `#b85c00`→`#ff7f0e`×2

## Warnings

- **W_PRIMITIVE_DELTA** @ series_a: primitives 6 -> 18 (placeholder/asset replacement)
- **W_PRIMITIVE_DELTA** @ series_b: primitives 4 -> 13 (placeholder/asset replacement)
