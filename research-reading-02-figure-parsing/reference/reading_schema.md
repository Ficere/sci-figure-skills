# `reading.json` schema（Agent 写完 → `validate_result.py` → `build_result.py`）

顶层：

| 键 | 必填 | 说明 |
|---|---|---|
| `case_id` | 是 | 原样保留 `case.json.case_id` |
| `status` | 是 | 按 `output_contract.status` 枚举（如 `answered|partial|insufficient_evidence|input_error`）：必做图片/原表全部解析才可 `answered`，否则只能下调 |
| `figures` | 是 | 每张必做图片一条（`source_id` = 输入相对路径，如 `artifacts/C01-fig1.png`；`sha256` 必须与文件一致） |
| `tables` | 是 | 每个必做表 id 一条（字面保真） |
| `claims` | 是 | 关键结论列表，逐条带 `kind`/`source_id`/`location`/证据 |
| `uncertainties` | 是 | 未报告、无法判断、冲突、人工复核项（列表，可为空但建议列全） |
| `unprovided_figures` | 建议 | 只有图注/未提供像素的图：`{figure, reason}`；不得带 `points/axes/series/values` |
| `contract_fields` | 否 | `output_contract` 标准映射之外的字段 |

`figures[]`：

| 字段 | 必填 | 说明 |
|---|---|---|
| `source_id` | 是 | 相对 `/input` 的图片路径 |
| `sha256` | 是 | 与输入文件一致（`inventory.json` 里有） |
| `figure_label` | 是 | 图号/描述，如 `Figure 1 panel (b)` |
| `kind` | 是 | `photograph` / `schematic` / `line_plot` / `scatter` / `bar_chart` / `box_plot` / `histogram` / `spectrum` / `micrograph` / `map` / `heatmap` / `mixed` / `table` / `other` |
| `quantitative` | 是 | true：有可提取数值/坐标；false：照片/示意图等无定量对象 |
| `axes` | quantitative=true 必填 | `[{name, label, scale: linear|log|categorical|other, unit, unit_status: stated|not_stated, tick_step?, note?}]`；`unit=""` 时 `unit_status=not_stated` 且必须有 `note` |
| `series` | 定量时至少 series 或 features 之一 | `[{name, legend?, trend?, value?, points:[{x?, y?, x_error?, y_error?, note?, evidence:{method, location}}]}]`；`method ∈ tick-read|pixel-calibrated|visual-estimate` |
| `features` | 可选/定量时与 series 二选一 | `[{name, value|description, unit?, note?, evidence:{location}}]`（比例尺、峰值、显著性标记、子图编号等） |
| `qualitative_reading` | 是 | ≥10 字符：图展示了什么、趋势/结构/条件 |
| `not_quantitative_reason` | quantitative=false 必填 | ≥8 字符：为什么没有定量对象（或只有定性信息） |
| `evidence` | 是 | `[{location, what}]`：依据在图的哪个面板/区域 |
| `limitations` | 是 | 列表（可为空）：误差线缺失、分辨率、重叠、过曝、图例缺失等 |
| `confidence` | 建议 | high/medium/low |

`tables[]`：`{table_id, caption_or_source?, columns[], rows[][], units?, notes?, literal_text?}`；
源表有结构化行时 `columns/rows` 必须逐格等于源表；无结构化行时用 `literal_text`（逐字原文）。

`claims[]`：

| 字段 | 必填 | 说明 |
|---|---|---|
| `claim_id` | 是 | 唯一 |
| `claim` | 是 | ≥8 字符的结论句 |
| `kind` | 是 | `direct_read`（直接可读）/ `inferred`（合理推断）/ `cannot_determine`（无法确定） |
| `source_id` | 是 | 输入图片路径或表 id（必须存在） |
| `location` | 是 | 面板/轴/行/列/像素区域 |
| `quote` + `reading_method: table_literal` | 表 direct_read 必填 | `quote` 必须是该表 `flat_text` 的逐字子串 |
| `evidence` + `reading_method` | 图 direct_read 必填 | `evidence` 写图上看得到什么；`reading_method ∈ tick_read|pixel_calibrated|visual_estimate|table_literal|computed` |
| `uncertainty` | 建议 | 数值范围/±误差 |
| `basis` | inferred 必填 | ≥10 字符：从哪些观察推出 |
| `why_not` | cannot_determine 必填 | ≥10 字符：缺什么导致无法判断 |

## `result.json` 映射

`result.json` 始终含 `case_id`、`status`、`result`（`domain/summary/figures/tables/report`）、
`claims`、`uncertainties`、`unprovided_figures`、`artifacts`，并补齐 `output_contract` 的每个键：
`figures/images`→figures，`tables`→tables，`report`→`reading_report.md`，`evidence/sources`→evidence，
其余取 `contract_fields[key]`。

## 最小骨架

见 `templates/reading.template.json`。
