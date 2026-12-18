---
name: source-bound-editable-diagram
description: 从来源材料生成或编辑科研示意图（机制图/关系图/流程图）与数据图表，交付可编辑分层 SVG、PNG/PDF 导出件、图例-数据映射与逐元素溯源；适用于“科学示意图生成与编辑 / editable relationship schematic / mechanism figure / pathway diagram / data-driven chart / legend consistency / source-bound drawing workorder”等场景。
---

# 科研示意图生成与编辑：从来源材料到可编辑图稿与合规导出

把**来源材料**（文字描述、数据表、原图、任务要求）变成一份**科学上成立、可继续编辑、可逐元素追溯**的图稿：
一份 `canonical.json` 内容模型 → 确定性渲染成**分层可编辑 SVG**（真实 `<text>`、每个实体一个命名 `<g>`）+
**PNG/PDF 导出件** + `changes.md` / `provenance.json` / `export_report.json` / `result.json`。

核心原则：**图里的每个实体、关系、数值和单位都必须能回到材料里的原句/原表**；布局、图例、导出都是
确定性的脚本行为，不靠"让生图模型凭印象画"。

## 何时使用

触发示例：
- 「根据这段机制描述/这张图/这个数据表，生成可编辑的科研示意图或机制图」「画一张 IL-6/STAT3 通路图」
- 「把 figure03 的实体关系画成示意图，箭头方向要对，抑制画 T 形」「生成论文可用的 SVG/PDF/PNG」
- 「按数据表画柱状图/折线图，图例颜色和分类一一对应，数据改了要能重绘」
- "create an editable relationship schematic from these sources", "make a mechanism/workflow diagram with
  source citations per element", "source-bound drawing workorder", "editable SVG/PDF figure".
- 编辑已有示意图：先把原图/当前模型读入 `canonical.json`（`enter` 现有节点/关系/数据），改内容模型后重渲染，
  而不是在 PNG 上涂改。

不要用本 Skill：
- 只要统计建模/显著性检验（不做推断统计）；只要正文写作/文献综述；海报/插画美化；
- 没有任何输入材料、要求凭空编造机制或数据的请求（本 Skill 拒绝编造，只如实标注缺失）。

## 不变量（任何一步都不能破）

1. **科学内容只来自输入**：实体、关系、方向（激活/抑制/结合/磷酸化/转运/表达/上下游）、数值、单位、分组
   都以输入文件为准；**不新增材料里没有的基因名、浓度、时间点、单位、效应量或结论**。材料没写的一律不画。
2. **可追溯**：每个 entity / relation 的 `source` 必须是 `{file, quote}`（原句逐字摘录）或
   `{note}`（如 "gold standard: task.md 第 3 条要求"）。`validate_canonical.py` 会把 quote 与文件做
   空白归一化后的子串比对；对不上就是硬错误。
3. **可编辑**：源文件是 SVG（不是位图包装）；文字是 `<text>`，实体是 `node-<id>` 组，按层 `<g data-layer>`；
   `<image>` 嵌入为 0。PNG/PDF 是预览/导出，不是唯一交付。
4. **图例/数据映射一致**：图表图例标签 = `series[].label`，颜色 = `series[].color`（固定映射）；数据列必须
   真实存在于 `data_file`；缺列/无数值直接校验失败；数据改了重跑即可重绘而图例映射不变。
5. **版面方向是硬要求**：`layout.orientation`（landscape/portrait）必须与最终画布宽高一致（脚本会强制）。
6. **不编造缺失**：来源缺失、字段冲突、无法确认的关系写进 `notes` 与 `changes.md`，状态标
   `unverified` / `note_only`；不假装已核实。

## 运行契约（以 `/input/case.json` + `/input/task.md` 为准）

- 输入：`/input/case.json`（含 `case_id`、`task_instruction`、`output_contract`）、`/input/task.md`、以及
  `/input/materials/`（或 `/input/` 下任意子目录）中的文本/数据/图片/PDF。
- 工作目录：`/app/work`（中间产物、`canonical.json`、报告）；最终结果：`/app/output`。
- 输出（默认前缀 `figure`，可从契约/任务读出的目标文件名用 `--prefix` 指定）：
  - `figure.svg`（可编辑源）+ `figure.png` + `figure.pdf`（+ 可选 `figure.tiff` / `figure.eps`）
  - `changes.md`、`provenance.json`、`export_report.json`、`layout_report.json`
  - `result.json`：**必须**含 `case_id` + `output_contract` 的每个字段（脚本自动填，可 `--assign key=value` 覆盖）。
- Skill 目录：`/skills/weekly-skill`（下文的 `$SKILL`）。脚本只依赖 Python 3 标准库；Pillow 用于 PNG/TIFF/PDF
  栅格预览；矢量 PDF 需要 `cairosvg` / `rsvg-convert` / `inkscape` 之一，缺失时自动退回 Pillow 栅格 PDF 并在
  `export_report.json` 如实标 `pillow-raster-pdf`。**SVG 生成永远可用**。
- 预算：64 模型请求 / 900 秒 / 每响应 16k tokens。脚本本身秒级；**不要反复重渲染超过必要次数**（通常 1–3 次）。
- 资源限制（提交包）：≤50 个 UTF-8 文本文件、单文件 ≤500KB、合计 ≤2MB、无符号链接。

## 工作流（按顺序执行，不要跳步）

### Step 0 — 侦察（~5 秒）

```bash
SKILL=/skills/weekly-skill; W=/app/work; O=/app/output; mkdir -p "$W" "$O"
python3 "$SKILL/scripts/probe_env.py" --work "$W"
```

记下 `render route` / `pdf route` / 字体。若没有 Pillow：仍可出 SVG，但 PNG/PDF 不可生成——在
`changes.md`/`result.json` 如实写限制，并把 `--formats svg` 结果交给 finalize（此时 finalize 会因缺 PNG/PDF 报
错；不要伪造二进制，改为在 result 中诚实标 `partial` 并说明——见"异常处理"）。

### Step 1 — 读题、清点输入、抽候选

```bash
python3 "$SKILL/scripts/read_case.py"   --input /input --work "$W"
python3 "$SKILL/scripts/extract_candidates.py" --input /input --work "$W"
```

- **完整读** `/input/task.md`、`/input/case.json`（尤其 `output_contract` 的每个键与 `task_instruction`）和所有
  `materials/` 文件。不要只看文件名/标签就假设内容。
- `$W/case_inventory.json`：全部输入文件（大小/sha256/类型）、`output_contract_keys`、任务线索（方向/格式关键词）。
- `$W/extracted_candidates.json`：候选实体（带出现次数和例证行）、候选关系（cue/头尾/文件:行/原句）、数据表清单
  （列名/行数/表头）。
- 候选只是**草稿**：逐条对照原句确认，丢弃不支持的；补上材料中明显但正则漏掉的实体/关系。数据文件是
  "actual source data"——图表值一律从它读，不要手抄数字进 JSON。

### Step 2 — 写 `/app/work/canonical.json`（唯一事实源）

Schema（完整字段见 `reference/canonical_model.md`；模板 `templates/canonical.template.json`）：

```json
{
  "figure_id": "figure03",
  "title": "一句真实、来自材料的图标题（可省略）",
  "subfigure": "A",
  "layout": {"orientation": "landscape|portrait", "width": 1800, "direction": "TB|LR",
             "show_relation_labels": true, "palette": ["#1f77b4"], "footer": "Sources: ..."},
  "entities": [
    {"id": "e_il6", "label": "IL-6", "sublabel": "cytokine", "kind": "protein",
     "compartment": "extracellular", "layer": 0, "order": 0, "group": "g1", "shape": "box",
     "source": {"file": "materials/mechanism.md", "quote": "IL-6 activates STAT3 in CD8+ T cells.", "line": 4}}
  ],
  "relations": [
    {"id": "r1", "from": "e_il6", "to": "e_stat3", "type": "activates", "label": "activates",
     "source": {"file": "materials/mechanism.md", "quote": "IL-6 activates STAT3 in CD8+ T cells."}}
  ],
  "groups": [{"id": "g1", "label": "IL-6/STAT3 signaling", "members": ["e_il6"], "color": "#1f77b4",
              "source": {"file": "materials/mechanism.md", "quote": "..."}}],
  "legend": [{"label": "Activation", "type": "activates"}],
  "charts": [
    {"id": "chart_a", "panel": "B", "chart_type": "grouped_bar", "title": "PD-1+ fraction",
     "x": "condition", "x_label": "CD8+ T-cell state", "y_label": "PD-1+ cells", "y_unit": "%",
     "data_file": "materials/expression.csv",
     "series": [{"column": "Control", "label": "Control", "color": "#4c78a8",
                 "error_column": "Control_sd"}],
     "show_values": true,
     "source": {"file": "materials/expression.csv", "quote": "Naive CD8+,42.1,3.2,44.5,2.9,41.8,3.5"}}
  ],
  "notes": ["材料未说明 X，故未画；待作者确认。"]
}
```

要点：
- **关系端点用 `from` / `to`**；`source` 专用于溯源（别把 `source` 写成实体 id）。
- `type` 用受控词表（`activates / inhibits / binds / phosphorylates / transports / expresses / contains /
  leads_to / associates / other`），图形语法见下表；材料用词不同用 `label` 保留原文措辞（如
  `"type":"activates","label":"promotes"`）。
- 布局：`direction` 默认 landscape→`LR`、portrait→`TB`。稳健做法是**显式给每个实体 `layer`**（0=最上游）、
  同层用 `order`；否则脚本按关系图做 SCC+最长路径分层（有环也能处理）。
- 标签：`label` 写图中的**科学名称**（大小写/希腊字母/上下标/单位按原文）；`sublabel` 写角色/类型。长标签会
  自动换行（≤4 行，最小 18 号）——不要为了塞进去而删词，拆成 `sublabel` 更清晰。
- 分组/区室：`group` 决定配色（`groups[].color`），`compartment` 是语义标签（同名同色）；**不要**把"包含"
  画成并列箭头——用 `type:"contains"` 或按层/分组表达。
- 图例：`legend` 显式列出（默认由出现过的关系类型自动生成，但显式更可控）；顺序即图例顺序，label 用读者能懂的词。
- 图表：`chart_type` = `bar | grouped_bar | line | dot`；`data_file` 相对 `/input`；`x` 是分类列；
  `series` 每项映射一列→标签→颜色（固定 hex，使图例与颜色一一对应）；标准差/标准误列用 `error_column`；
  `y_unit` 写进 y 轴标题；`show_values` 柱状图默认显示数值。只画数据表里真实存在的列与行。
- **溯源写法**：`"file"` 用相对 `/input` 的路径（或唯一文件名）；`"quote"` 必须是原文的**逐字片段**
  （空白差异自动归一化）。材料是 PDF/图片而无法逐字引用时，用 `{"file": "...", "note": "p.2: ..."}` 或
  `{"note": "gold standard: ..."}`，校验会标 `unverified` / `note_only`（不阻塞，但诚实）。别编 quote。
- 若有无法从材料确认但任务"暗示"的内容：不要写进实体/关系；写进 `notes`。

关系图形语法：

| type | 图形 | 默认标签 |
|---|---|---|
| `activates` | 实线箭头 → | Activation |
| `inhibits` | 虚线 + T 形平头 ⊣ | Inhibition |
| `binds` | 实线箭头 → | Binding |
| `phosphorylates` | 实线箭头 →（可在 label 写 P/磷酸化位点） | Phosphorylation |
| `transports` / `expresses` / `leads_to` | 实线箭头 → | Transport / Expression / Leads to |
| `contains` | 实线箭头 →（层级关系；group 表达并列） | Contains |
| `associates` | 双向箭头 ↔ | Association |

### Step 3 — 校验内容模型

```bash
python3 "$SKILL/scripts/validate_canonical.py" --canonical "$W/canonical.json" --input /input \
  --out "$W/validation.json"
```

必须 `RESULT: PASS`。常见错误：
- `E_PROVENANCE_QUOTE`：quote 不在文件里 → 回原文复制准确片段（不要"差不多"）。
- `E_PROVENANCE_FILE`：路径写错 → 用 `/input` 相对路径或唯一文件名。
- `E_REL_NODE`：端点拼错/未声明 → 修 id。
- `E_CHART_SERIES` / `E_CHART_X`：列名不在 csv 表头 → 核对表头（空格/大小写/BOM）。
- `E_PROVENANCE_MISSING`：实体/关系没有 `source` → 补原句或 `{"note": ...}`。
- 警告（未知类型/自环/重复关系/组无来源）逐条处理或写明理由。

### Step 4 — 渲染 + 看图自检

```bash
python3 "$SKILL/scripts/render_diagram.py" --canonical "$W/canonical.json" --input /input \
  --outdir "$O" --work "$W" --prefix figure --formats svg,png,pdf
```

脚本产出 SVG/PNG/PDF 与 `layout_report.json`。**能看图就打开 `$O/figure.png` 实际看**（或让运行环境读图），核对：
1. 每条关系的起止/方向/线型与材料一致（抑制是 T 形，不是箭头；激活不是 T 形）；
2. 每个实体/标签都在、没被裁切；长标签换行正常；sublabel 没和标签重叠；
3. 箭头不穿文字、标签不压节点、边标签不重叠/不出画布；
4. 布局方向对（横版宽>高、竖版高>宽），整体像一张可直接进论文的图。
5. 图表：柱子/折线对应数据表数值（对照 `layout_report.json` 的 `values`）；图例标签/颜色与 series 一致；
   轴标题含单位；误差棒对应正确的 SD 列；x 标签不重叠。
发现问题改 `canonical.json`（调 `layer/order`、拆 `sublabel`、改 `direction`、调 `width`、增 `groups` 配色、
改图标题），重跑 Step 3–4。**不要手改 PNG**；SVG 只做最后微调（改文字/颜色后切回 canonical 保持同步）。
如果模型/环境不能看图：用 `layout_report.json` 核对节点/边数量、`edges[].points` 是否越界、图表 `values` 是否
等于 csv；在 `changes.md` 如实写"未做人工目视验证"。

### Step 5 — 交付门禁 + 组装

```bash
python3 "$SKILL/scripts/finalize.py" --canonical "$W/canonical.json" --outdir "$O" --work "$W" \
  --input /input --prefix figure
```

`finalize` 会：重跑内容校验；检查 SVG 可编辑（`<text>` 数、实体 `data-role`、无 `<image>`、分层组）；
PNG 非空白且尺寸=画布；PDF 头尾合法；画布方向符合 `orientation`；边数/图表数据无错；然后写
`changes.md`（已有手写版则保留）、`provenance.json`、`export_report.json`、`result.json`，最后打印
`FINALIZE PASS`。必须看到 **PASS**（退出码 0）。

`result.json` 的契约字段默认按关键字映射（`editable_source`→`figure.svg`、`exports`→三个产物、
`legend`/`provenance`/`change_log`→对应文件…）。若字段含义特殊，先看 `$W/case_inventory.json` 的
`output_contract`，用 `--assign key=value` 覆盖（可多次）。目标文件名若契约指定（如 `figure03.svg`），在
Step 4/5 用 `--prefix figure03` 并在 result 里对应。

### Step 6 — 收尾自检（提交前最后一次）

- `/app/output` 里：`figure.svg`、`figure.png`、`figure.pdf`、`changes.md`、`provenance.json`、
  `export_report.json`、`layout_report.json`、`result.json` 全部非空；`result.json` 的 `case_id` 与输入一致且
  包含每个契约字段；`checks.gate == "PASS"`。
- `provenance.json` 中每个 entity/relation 的 `verification.status` 是 `verified`（或已说明的
  `note_only`/`unverified`）；没有把未核实的内容写成 verified。
- 没有把任何来源不存在的实体/关系/数值写进图/结果；`notes` 已列不确定项。
- 交付包**只含文本**（SVG/JSON/MD/PY 等）；PNG/PDF 只出现在运行时输出目录，不进提交包。

## 输入形态与异常处理

- **没有 case.json / output_contract**：`read_case.py` 仍会清点 `/input`；默认交 `figure.svg/png/pdf` +
  `result.json`（含 `artifacts` 等），在 notes 说明契约缺失。
- **材料只有 PDF/图片**：读文件内容（用环境可用解析工具/OCR/看图能力）提取实体与关系；`source.file` 写该文件，
  quote 用可读到的原文（PDF 文本层）或改为 `{"file":..., "note":"p.X: ..."}`；不要编造。
- **来源互相矛盾**：不要静默选一个；选有直接证据的写法，并在 `notes` 写冲突双方与取舍理由；`changes.md`
  的 Limitations 也会带出。
- **任务要求"编辑已有图"**：把输入图/旧模型读入并写成 `canonical.json`（`enter` 现有节点/关系/数据与版面），
  用 `changes.md` 记录改动（增/删/改的实体、关系、图例、数据映射、层级），脚本可给出前后 provenance 对比。
- **输出格式不是 SVG/PNG/PDF**：`--formats` 支持 `svg,png,pdf,tiff,eps`；其它（如可编辑 DOCX/PPTX）不在本
  Skill 范围——如实写 `result.json` 的 `status:"partial"` 与限制，不伪造文件。
- **字体缺失（CJK 方块）**：设 `SCI_FIG_CJK_FONT=/path/NotoSansCJK-Regular.ttc`；SVG 仍保留正确文字（字体族
  回退列表已含 Noto CJK）；PNG 缺字时在 `export_report.json` 的 warnings 如实记录，不要谎称已检查。
- **无矢量 PDF 转换器**：自动用 Pillow 栅格 PDF，并在 `export_report.json` 标 `pillow-raster-pdf`
  （`pdf.vector=false`）；同时交付可编辑 SVG，避免"只有位图"。
- **数据表与图例/单位不符**：以数据表列名与单位为准；若任务文本与表冲突，在 notes 记录并在图上按表绘制，
  不要改数据。缺 SD 列就不要画误差棒（别猜值）。
- **没有 Pillow（不能出 PNG/PDF）**：交 SVG + `result.json` 并在 `status` 标 `partial`、`checks` 中写
  `png_missing` 原因；不要写假 PNG/PDF。
- **画布放不下**：脚本会自动加宽/加高并保持方向；仍放不下就减小 `width`、减少装饰或把长标签拆 `sublabel`，
  不删内容。

## 参考

- `reference/canonical_model.md` — 字段 schema、id 规范、溯源对象、常见错误
- `reference/relation_semantics.md` — 关系语法、方向/层级规则、图例约定
- `reference/chart_rules.md` — 数据驱动图表：列映射、误差棒、轴/单位、图例、数据更新重绘
- `reference/provenance_and_exports.md` — 溯源校验、导出预设、可编辑性检查、降级路径
- `reference/quality_checklist.md` — 评分维度→可勾选自检清单
- `templates/canonical.template.json`、`templates/result.template.json`、`templates/changes.template.md`
- `examples/synthetic_case/` + `examples/example_output/` — 合成示例（非正式案例）
- `scripts/selfcheck.py` — 23 项端到端自检（合成材料；含负例/确定性/数据重绘/竖版/纯图表）

## 本 Skill 的能力边界

- 不生成统计推断结论（p 值/显著性/模型拟合）；只把表里的数值画对。
- 不做艺术插画、照片级重绘、海报版式。
- 布局是通用分层布局，不保证复刻原图的精确坐标；需要保留原排布时显式给 `layer`/`order`。
- 图稿的科学正确性最终由作者/审稿人核对；本 Skill 保证的是"图上的每个元素都能回到你给的来源"。
