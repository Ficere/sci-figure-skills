---
name: research-figure-reading
description: 科研阅读 02｜科研图表解析：对包里给出的每张真实图片和 material.json 里的全部字面原表做有边界的结构化解析——识别图型（照片/示意/折线/散点/柱状/箱线/光谱/显微）、坐标轴类型与刻度、单位与量级、图例/系列/数据点/误差线/峰位/比例尺/显著性标记、表头/分组/条件；给出带定位与读取方式的数值、可读趋势、推断与无法确定的边界；未给像素的图只列缺口不构造。适用于「读这张图/提取曲线数据/解析科研图表/从图里读坐标轴与单位/对照表格与图注/哪些量读不出来」等请求；输出 reading_report.md、figures.json、tables.json、claims.json、evidence.json、run_notes.md 与含 case_id 及 output_contract 字段的 result.json。
---

# 科研阅读 02｜科研图表解析：读得准、提得全、讲得清、交得出

把图片与字面表格读成**结构化、可复核**的结果：每个数值/结论能指回面板、刻度、像素区域或
表格行/列；轴类型与单位不猜；图上可直接读、合理推断、无法确定三者分开写；没给像素的图
只列缺口，绝不构造点/轴/误差线。

## 何时使用

- 「解析这张科研图/这个 Figure 的坐标轴、单位、数据点、误差线、比例尺」「从折线/柱状/谱图
  提取可复现数据」「把原表逐字整理成结构化表」「图注/正文与图是否一致」「哪些量读不出来」。
- 输入：`/input/case.json` + `/input/task.md` + 材料：`artifacts/*.png|jpg` 真实图片、
  `material.json`（含字面表与图注文字）、可能还有 PDF/其它 JSON/CSV。
- 输出：`/app/output/reading_report.md`、`figures.json`、`tables.json`、`claims.json`、
  `evidence.json`、`run_notes.md`、`result.json`（必含 `case_id` 与 `output_contract` 每个字段）。

**不适用**：凭图判断物质组成/机制/因果、替作者重算 p 值、生成原论文没给像素的图、把提醒/摘要
当科学结论。读不出就写 `cannot_determine`/`uncertainties`。

## 不可违反的规则

1. **必做对象 = 清单内图片 + material.json 全部字面表**：`case.json.organizer_supplied_scope`
   的 `required_actual_image_files`（附 sha256）与 `required_literal_source_table_ids`
   全部要在 `figures[]` / `tables[]` 有对应条目；只给图注没给像素的图列 `unprovided_figures[]`，
   **不构造**。
2. **以实际材料为准**：领域/图型旧标签可能被更正；看真实图片与 material.json，不按标签猜图型。
3. **字面表逐格保留**：`tables[].columns/rows` 必须与源表逐格一致（顺序、大小写、数字格式、
   缺失符号原样）；源表无结构化行时用 `literal_text` 逐字摘 `flat_text`。不改表、不换列、不补值。
4. **轴与单位**：每个定量轴写 `label`/`scale`(linear|log|categorical|other)/`unit`/`unit_status`；
   图上未标单位写 `unit=""`+`unit_status="not_stated"`+`note` 并进 `uncertainties`，不当无量纲；
   对数轴用 `calibrate.py --scale log`；双轴分别记 `y`/`y2`。
5. **每个数值可回放**：`series[].points[]` 每点带 `evidence.method`
   （`tick-read`/`pixel-calibrated`/`visual-estimate`）与 `evidence.location`；像素标定记录
   刻度像素/数值与目标像素；近似读数标 ± 范围。
6. **图像 sha256 校验**：`figures[].source_id` 为相对 `/input` 的路径，`sha256` 与文件一致
   （`inventory.json` 可查）；sha 不符或文件缺失写 `uncertainties` 并降级 `status`。
7. **照片/示意图不硬凑定量**：`quantitative=false` + `not_quantitative_reason`；有比例尺就提取
   比例尺像素长度与换算实际尺寸作为 `features`。
8. **结论分三类**：`claims[].kind` = `direct_read`（图中/表中直接可读）/ `inferred`（给 `basis`）/
   `cannot_determine`（给 `why_not`）；每条带 `source_id`（真实图片路径或表 id）与 `location`；
   表 `direct_read` 必须给逐字 `quote`；图 `direct_read` 必须给 `evidence` 与 `reading_method`。
9. **诚实状态**：`status` 按 `output_contract.status` 枚举；必做图/表未全部解析不能写
   `answered`；缺像素图不算任务缺项（列缺口即可）；异常写进 `uncertainties`/`run_notes.md`。
10. **文本交付**：`/app/output` 只放 `.md/.json/.txt`；裁剪/放大图只写 `/app/work`；不预置答案。

## 运行契约

| 项 | 约定 |
|---|---|
| Skill 目录 | `/skills/weekly-skill`（`SKILL.md`、`scripts/`、`reference/`、`templates/`、`examples/`） |
| 输入 | `/input/case.json`、`/input/task.md`、`/input/artifacts/*`、`/input/material.json` 等 |
| 工作目录 | `/app/work`（`environment.json`、`inventory.json`、`tables.json`、`tables.md`、裁剪图、`reading.json`） |
| 输出目录 | `/app/output` |
| 预算 | 64 次模型请求、900 秒、每次 16384 token；先交可复核的部分结果再补 |
| 资源限制 | 文本资源 ≤50 文件、单文件 ≤500KB、总计 ≤2MB、无符号链接；脚本优先 stdlib（PNG 内置解码；Pillow 存在时自动作为快路径；OCR/PDF 工具按运行时可用性） |
| 输出文件 | `reading_report.md`、`figures.json`、`tables.json`、`claims.json`、`evidence.json`、`run_notes.md`、`result.json` |
| 状态 | `answered`｜`partial`｜`insufficient_evidence`｜`input_error`（以契约枚举为准） |

## 工作流（按顺序执行，命令可直接复制）

```bash
SKILL=/skills/weekly-skill; W=/app/work; O=/app/output; I=/input
mkdir -p "$W" "$O"
```

### Step 0 — 环境、输入与必做范围

```bash
python3 "$SKILL/scripts/probe_env.py" --work "$W"
python3 "$SKILL/scripts/discover_input.py" --input "$I" --work "$W"
```

看 `ROUTE image_decode=…`、`CASE_ID`、`DOMAIN`、`SCOPE_TASK`、`UNPROVIDED`、
`REQUIRED_IMAGES`（ok / sha_match）、`REQUIRED_TABLES`、`PROBLEMS`。`discover_input.py`
退出码 2 表示必做图片缺失或 sha 不符——记录并在 `uncertainties` 说明，不要当成功。
完整读 `$I/task.md` 与 `case.json.task_instruction`。

### Step 1 — 抽取字面表

```bash
python3 "$SKILL/scripts/tables.py" --input "$I" --work "$W"
```

输出 `$W/tables.json` 与 `$W/tables.md`：每个必做表 id 的 `columns/rows`（或 `literal_text`/
`flat_text` 原文）、是否找到、所在文件/json 路径。`rows` 为空时从 `tables.md` 的
`literal_blob` 抄 `literal_text`。MISSING 的 id 不补造。

### Step 2 — 逐张读图（关键步骤）

先用眼/运行时图像查看工具看整图（或 `crop` 放大后看），再用像素工具核对：

```bash
python3 "$SKILL/scripts/figure_tools.py" inspect --img "$I/artifacts/C01-fig1.png"
python3 "$SKILL/scripts/figure_tools.py" stats   --img "$I/artifacts/C01-fig1.png"
python3 "$SKILL/scripts/figure_tools.py" crop    --img "$I/artifacts/C01-fig1.png" \
    --box 0,0,600,400 --scale 2 --out "$W/fig1_xaxis.png"
python3 "$SKILL/scripts/figure_tools.py" column  --img "$I/artifacts/C01-fig1.png" --x 170 --threshold 120
python3 "$SKILL/scripts/figure_tools.py" row     --img "$I/artifacts/C01-fig1.png" --y 110 --threshold 120
python3 "$SKILL/scripts/figure_tools.py" probe   --img "$I/artifacts/C01-fig1.png" --at 170,110
```

- `crop/column/row/probe/stats` 帮你找刻度线、轴框、曲线/柱顶的像素位置；**裁剪图只写
  `$W`**。若运行时可直接看图，先用视觉确认图型、轴标题、单位、图例、面板编号、误差线、
  比例尺、显著性标记，再用像素工具核对数值。
- 坐标轴/单位/图例/误差线按 `reference/figure_reading_rules.md` 逐项提取；照片/示意图按
  规则写 `quantitative=false` 与原因；有比例尺就量像素并换算。
- 读数换算：

```bash
# 线性轴：刻度像素 p1,p2 对应数值 v1,v2；目标像素 -> 数值
python3 "$SKILL/scripts/calibrate.py" --axis x --scale linear --p1 40 --v1 0 --p2 300 --v2 10 --pixel 170
# 对数轴
python3 "$SKILL/scripts/calibrate.py" --axis y --scale log --p1 100 --v1 1 --p2 300 --v2 100 --pixel 200
```

把换算用到的刻度像素/数值与目标像素写进该点的 `evidence.location` 或 `note`，便于复算。
误差线类型（SD/SEM/CI）能判断就写，不能判断放 `limitations`/`uncertainties`；显著性标记只
记录符号与图注说明。

### Step 3 — 写 `$W/reading.json`

按 `reference/reading_schema.md`（模板 `templates/reading.template.json`）：

- `figures[]`：每张必做图片一条（`source_id`、`sha256`、`figure_label`、`kind`、
  `quantitative`、`axes`/`series`/`features`、`qualitative_reading`、`evidence`、
  `limitations`、`confidence`）；定量图为 `series[].points[]` 逐点写数值+证据；
  非定量写 `not_quantitative_reason`。
- `tables[]`：每个必做表 id 一条，逐字复制 `columns/rows`（或 `literal_text`）。
- `claims[]`：关键结论，分 `direct_read`/`inferred`/`cannot_determine`，带 `source_id` +
  `location`；表直接读给 `quote` + `reading_method:"table_literal"`；图直接读给 `evidence` +
  `reading_method`；推断给 `basis`；无法确定给 `why_not`。
- `uncertainties`、`unprovided_figures`（只给图注没给像素的图号 + 原因）、`contract_fields`。

### Step 4 — 校验（硬门禁）

```bash
python3 "$SKILL/scripts/validate_result.py" --result "$W/reading.json" \
  --inventory "$W/inventory.json" --tables "$W/tables.json" --case "$I/case.json"
```

`RESULT: PASS` 才继续。报错按提示修：必做图/表未覆盖→补；sha 不符→用 `inventory.json`
的正确值；表行/列不一致→逐格对回 `tables.json`；缺轴/单位状态/点证据/claim 字段→补；
把必做图片列进 `unprovided_figures` 会被拒。

### Step 5 — 组装交付物

```bash
python3 "$SKILL/scripts/build_result.py" --work "$W" --out "$O" --input "$I"
```

生成 `reading_report.md`、`figures.json`、`tables.json`、`claims.json`、`evidence.json`、
`run_notes.md`、`result.json`。

### Step 6 — 交付自检

- 覆盖表：所有必做图片（✓sha）与原表（✓行数/列数）都解析；缺口只列在 `unprovided_figures`；
- 报告中每个定量图有轴/单位/系列/点（带读取方式）；每张表逐字正确；
- `result.json` 含 `case_id`、`status` 与全部 `output_contract` 字段；
- 状态不高于完成度；抽取/输入问题记录在 `run_notes.md`；outputs 只有文本。

## 输出契约（result.json）

```json
{
  "case_id": "原样保留",
  "status": "answered|partial|insufficient_evidence|input_error",
  "result": {"domain": "...", "summary": {"figures": 1, "tables": 2, "claims": 5},
             "figures": [], "tables": [], "report": "reading_report.md"},
  "claims": [{"claim_id": "K01", "claim": "...", "kind": "direct_read", "source_id": "...",
              "location": "...", "quote": "...", "reading_method": "table_literal", "uncertainty": "..."}],
  "uncertainties": [],
  "unprovided_figures": [],
  "artifacts": {"report": "reading_report.md", "figures": "figures.json", "tables": "tables.json",
                "claims": "claims.json", "evidence": "evidence.json", "run_notes": "run_notes.md"}
}
```

`output_contract` 的 `result`/`claims`/`uncertainties` 按上表；其它键按 `reading_schema.md`
映射或 `contract_fields`。

## 异常与降级

| 情况 | 处置 |
|---|---|
| 必做图片缺失/sha 不符 | `discover_input.py` 报 PROBLEMS；`uncertainties` 记录；该图不伪造条目；`status=partial` |
| 图片无法解码/格式不支持 | 看 `probe_env` 的 `image_decode`；用运行时工具查看或转 PNG 到 `$W` 再 `inspect` |
| 无坐标轴/刻度 | `quantitative=false` + `not_quantitative_reason`（照片/示意图）；有比例尺则量比例尺 |
| 轴无单位/对数轴/双轴 | `unit_status=not_stated` + `note`；`--scale log`；分别记 `y`/`y2` |
| 图例缺失/曲线重叠/过曝/裁剪 | 写 `limitations` + `uncertainties`；只读可靠部分；读不出 → `cannot_determine` |
| 原表找不到/无结构化行 | MISSING 不补造；用 `literal_text` 逐字摘 `flat_blob`；`uncertainties` 记录 |
| 原表与正文/图不一致 | 逐字保留并在 `uncertainties` 记录冲突，不静默选一个 |
| 只有图注没有像素的图 | `unprovided_figures[]` 写图号 + 原因，不构造点/轴/误差线 |
| 输入不是标准 case.json | 从嵌套键找 scope；仍找不到就读 `task.md` 与材料，在 `uncertainties` 说明 |
| 超长/多图 | 先 `inspect`/`crop` 关键区域，逐图写；预算内先交 `partial` 再补 |

更多规则见 `reference/figure_reading_rules.md`、`reference/table_fidelity.md`、
`reference/reading_schema.md`、`reference/guardrails.md`。

## 自查与示例

- 合成示例：`examples/synthetic_case/`（自检运行时生成 PNG + 虚构表 + 图注文字）+
  `examples/example_output/`（完整产物，明确标为示例，**不是**正式案例答案）。
- 一键自检（完整流程 + 23 个负例 + PNG 解码/校准/裁剪测试）：

```bash
python3 "$SKILL/scripts/selfcheck.py" --work /app/work
```

脚本只读 `$I`、只写 `$W` 与 `$O`；不联网、不调用模型、除 Pillow 可选外不依赖第三方包。
