---
name: mechanism-pathway-diagram
description: 从论文/机制材料抽取生物实体、区室与相互作用，生成带可编辑分层 SVG、PNG/PDF 导出、图例与数据编码的机制图/通路图；区分基因（斜体）与蛋白、跨膜受体定位在膜内、激活/抑制/磷酸化/泛素化/结合/募集/转运/表达/降解/反馈用不同箭头端点，每个实体/相互作用带 file#Lx 来源与证据等级。适用于「画机制图/通路图」「把机制描述画成信号通路图」「biological mechanism/pathway diagram」「signaling pathway figure」等请求。
---

# 生物机制图与通路图（实体/作用语义 + 可编辑源文件）

把「一段机制材料」变成一张**实体定位正确、相互作用语义可分、图例/数据编码自洽、
别人能改一个标签再导出**的机制图/通路图。核心做法：先把材料抽成 `canonical.json`
（区室 → 实体 → 相互作用 → 证据等级 → 图例/编码），再用确定性布局渲染分层 SVG，
同一份绘制指令出 PNG/PDF，最后逐项校验。不靠生图模型「平铺节点随便连线」。

## 何时使用

触发：「根据材料画 EGFR/MAPK 信号通路图」「把这段机制/调控描述画成通路示意图」
「画带细胞膜/胞质/胞核区室的机制图」「输出可编辑 SVG + PNG/PDF」「draw a biological
mechanism / pathway diagram with compartments and interaction semantics」。

不适用（换别的流程）：只改一张已有图的颜色/文字（局部编辑）；只做表达量统计/显著性
检验（统计分析）；实验方案设计；论文排版/版式美化；需要写实 3D 分子结构图。

## 硬不变量

1. **只用材料里的实体与相互作用**（或权威命名/ID 并标注 `id_source`）：不新增基因/蛋白、
   不猜一条没写的通路、不把「推断」写成「已证实」。缺口/冲突进 `uncertainties`。
2. **实体/区室定位正确**：基因是斜体符号（`TP53`），蛋白是正体名称（`p53 protein`），
   复合物/家族/物种前缀写清；同名异义必须区分（实体标签唯一）；跨膜受体放在 `kind:
   membrane` 的区室并标 `membrane_spanning: true`；受体不画在膜内、核内蛋白不放胞质。
3. **相互作用语义可区分**：激活→箭头；抑制→T 形端（`inhibition`/`inhibit`）；磷酸化→
   箭头 + P 标记；泛素化→箭头 + Ub 标记；结合→双向箭头；募集/转运/表达/降解/反馈各按
   约定线型/颜色；证据弱（weak）→虚线、推断（inferred）→点线；图例逐项说明。
4. **每个实体和相互作用都有来源**：`source`/`source_ref` = `file#Lx`，`evidence` = 原文
   摘录；`validate_mechanism.py` 回读源文件核对摘录，改写句不算。
5. **图例与图面一致**：用到的实体类型、相互作用类型都要有图例项；`weak`/`inferred`
   证据等级与 `data_encoding` 自动进入图例；颜色/大小/粗细与映射数据一致。
6. **三层交付**：分层命名 SVG（可编辑源）+ 真 PNG + 真 PDF + `changes.md` + `result.json`
   （`case_id` + 契约全部字段）。
7. **不伪造环境能力**：无字体/无栅格器/无 PDF 转换器时按「环境降级」如实报告。

## 运行契约

- 输入：`/input/case.json`、`/input/task.md`、材料（论文段落 `.md/.txt/.pdf/.docx`、
  图注、数据表等）以及可能存在的 `artifacts/figure-workorder.json`（`read_case.py` 会读取
  并记录）。`case.json` 的 `output_contract` 可能是**文件路径映射**，也可能是**结果字段名
  列表**（`["case_id","status","editable_source","export_artifact","content_map",
  "compliance_checks","exceptions"]`）或字段→说明——`core.parse_contract` 自动区分。
- 输出：`/app/output/`（`diagram.svg`、`diagram.png`、`diagram.pdf`、`changes.md`、
  `result.json`、`content_map.json`、`compliance_checks.json`；契约指定别的文件名时
  `finalize.py` 生成别名）。
- 工作目录：`/app/work/`；Skill：`/skills/weekly-skill/`。
- 预算 64 请求 / 900 秒 / 16384 tokens。每步先落盘，保证中断有可检查产物。
- 依赖：Python 3 标准库 + Pillow（首选）；`python-docx`/`pdftotext` 可选（读材料）。

## 工作流

```bash
SKILL=/skills/weekly-skill; W=/app/work; O=/app/output; IN=/input
mkdir -p "$W" "$O"
```

### Step 0 — 侦察环境

```bash
python3 "$SKILL/scripts/probe_env.py" --work "$W"
```

记下 `png route`、`pdf route`、`CJK font`（没有 CJK 字体见「环境降级」）。

### Step 1 — 读题 + 清点输入与契约

```bash
python3 "$SKILL/scripts/read_case.py" --input "$IN" --work "$W"
```

产出 `case_digest.json`（`case_id`、`output_contract_files`、
`output_contract_result_fields`、`workorder`、材料清单+sha256、`task.md`）、`contract.json`
与 `materials_text/`（可读材料纯文本，带行号可对照；PDF 无文本层会标
`pdf-no-text-layer`）。**完整读 `/input/task.md`**、workorder 与 `output_contract`。

### Step 2 — 抽取候选（区室 / 实体 / 相互作用）

```bash
python3 "$SKILL/scripts/extract_mechanism.py" --input "$IN" --work "$W" --write-skeleton
```

产出 `extracted.json`（候选区室/实体/相互作用，带 `file#Lx`+摘录）与
`canonical.draft.json`。**草稿只是线索**，必须逐条核对：

| 材料里的写法 | canonical 落点 |
|---|---|
| 「胞外/细胞膜/细胞质/细胞核/线粒体…」 | `compartments`（`kind`: extracellular/membrane/cytoplasm/nucleus/organelle），按从外到内 `order` |
| 基因符号（`TP53`、`MYC`，常斜体） | `entity_type: gene`（图上斜体），`label` 用基因符号 |
| 蛋白/受体/激酶/磷酸酶/转录因子 | `entity_type: protein/receptor/...`，正体名称；受体标 `membrane_spanning: true` |
| 复合物 / 家族 / 配体 / 代谢物 / 细胞类型 | `complex` / `family` / `ligand` / `metabolite` / `cell_type`（复合物双线框、家族虚线框、代谢物椭圆） |
| 「X 激活/促进 Y」 | `kind: activation` |
| 「X 抑制/阻断 Y」 | `kind: inhibition`（T 形端） |
| 「X 磷酸化/泛素化 Y」 | `kind: phosphorylation` / `ubiquitination`（带 P / Ub 标记） |
| 「X 结合 Y」 | `kind: binding`（双向箭头） |
| 「X 募集 Y」「X 易位入核」 | `kind: recruitment` / `transport`（跨区室） |
| 「X 促进 Y 的表达」「X 降解 Y」 | `kind: expression` / `degradation` |
| 「反馈/负反馈/回路上调」 | `kind: feedback` |
| 「可能/推断/proposed/putative」 | `evidence_level: inferred`（点线）；「弱/部分」→ `weak`（虚线）；直接陈述→`reported/strong/moderate` |
| 数值（log2FC、表达量、置信度、p 值） | `value`+`unit` 或 `data_encoding`（不得改数值） |

命名核对清单：基因斜体 vs 蛋白正体、物种前缀（`human EGFR`）、复合物 `A–B`、家族
`X family`、同义名/旧名（放 `aliases`）、权威 ID（`id_source` 如 `UniProt:P00533`、
`NCBI:4609`）。**实体 `label` 全图唯一**（同名基因与蛋白必须用不同写法，例如
`TP53`（gene，斜体）与 `p53 protein`（protein））。

### Step 3 — 写 `canonical.json`（单一事实源）

schema 见 `reference/canonical_model.md`，语义/图元/配色见
`reference/semantics_and_style.md`：

- `case_id`、`diagram_type: mechanism`、`title`、`subtitle`、
  `layout.orientation`（`portrait`=区室自上而下堆叠[默认]；`landscape`=区室从左到右）。
- `compartments`：`{id, label, kind, order}`；从胞外 → 膜 → 胞质 → 核 排 `order`。
- `entities`：`{id, label, entity_type, compartment, sublabel, membrane_spanning,
  species, id_source, aliases, value, unit, source, evidence}`。
  **同一区室内实体按 `entities` 数组顺序从左到右排**（把通路上游写在前面）；
  跨区室的同一分子（如胞质 ERK 与核内磷酸化 ERK）用不同标签（`ERK` / `p-ERK`）并写清
  `sublabel`，用 `transport` 边连接。
- `interactions`：`{id, source, target, kind, style?, label, evidence_level,
  confidence?, source_ref, evidence}`；`style` 省略时按 `kind` 与 `evidence_level` 判定。
- `legend`：覆盖用到的 `entity_type` 与 `interaction kind`（`key` 即类型名）；写明端点/
  线型含义（如「抑制（T 形端）」「基因（斜体）」）。
- `data_encoding`：`channel` ∈ `node_size|node_color|edge_width|edge_color`；`mapping`
  `{key, value}` 且 `key` 为实体/相互作用 id；数值来自输入（如 log2FC）。
- `uncertainties`（推断/矛盾/缺口）、`annotations`（脚注）、`provenance`。

### Step 4 — 校验

```bash
python3 "$SKILL/scripts/validate_mechanism.py" \
  --canonical "$W/canonical.json" --input "$IN" --work "$W"
```

必须 `RESULT: PASS`。拦截：重复 id/标签冲突、未知 `entity_type`/`kind`/`style`/
`evidence_level`/区室、悬空相互作用、`membrane_spanning` 却不在 `membrane` 区室、
`confidence` 越界、无来源、**摘录与来源行不符**、图例未覆盖、编码键不存在、`transport`
同区室警告、基因标签带 "protein"/蛋白标签带 "gene" 警告、物种前缀缺失警告。
材料缺失时 `source` 用 `unspecified` + `uncertainties`（默认拦下，`--no-provenance` 仅
草稿显式放行，绝不能编引用）。

### Step 5 — 渲染 SVG + PNG + PDF

```bash
python3 "$SKILL/scripts/render_mechanism.py" \
  --canonical "$W/canonical.json" \
  --out-svg "$O/diagram.svg" --out-png "$O/diagram.png" --out-pdf "$O/diagram.pdf" \
  --report "$W/layout_report.json"
```

渲染器行为（确定性）：

- **区室带**：`portrait` 时区室是横行带（顶部胞外 → 底部胞核），`landscape` 时是竖列带；
  膜区室用淡黄底 + 虚线双层提示；带标题在左上。
- **实体**：基因斜体（italic 字体，SVG 带 `font-style="italic"`）；受体加粗边框、跨膜
  实体两侧画 TM 短棒并显示「跨膜 TM」；复合物双线框；家族虚线框；代谢物/细胞类型/细胞器
  椭圆；配体顶部色条。`sublabel`、ID、物种、数值逐行显示，自动换行不删字。
- **相互作用**：同区室相邻实体直连；同区室不相邻走区室下方通道；相邻区室直接穿过间隙；
  跨多区室走右侧（landscape 为下侧）专用通道；自环走下方小回环。激活绿箭头、抑制红 T 形、
  磷酸化蓝箭头+P 圆标、泛素化紫箭头+Ub 圆标、结合青双向、表达/反馈紫虚线、转运橙箭头、
  降解灰虚线、弱证据虚线、推断点线。
- **图例**：实体类型样例（形状/斜体/双线/虚线）、相互作用类型样例（真实端点/线型/颜色）、
  证据等级（strong/moderate/weak/inferred/reported 实际用到的）、数据编码范围与含义。
- **SVG 结构**：`<metadata id="diagram-provenance">` 内嵌全部区室/实体/相互作用/来源；
  图层 `layer-compartments`、`layer-interactions`、`layer-entities`、`layer-legend`、
  `layer-annotations`；每个实体 `<g id="entity-<id>" data-entity-type data-compartment
  data-source data-evidence data-membrane-spanning>`；每条相互作用
  `<g id="interaction-<id>" data-source data-target data-kind data-style
  data-evidence-level data-source-ref>`。改标签 = 改 `<text>` 或 `canonical.json` 重渲染。
- **分辨率**：画布宽 <1500px 自动 2×；PNG 至少 1500px 宽；SVG 矢量可缩放。
- **PDF**：有 cairosvg/rsvg-convert/inkscape 时矢量导出，否则 Pillow 300dpi 光栅 PDF
  （`layout_report.pdf_vector=false`，记录在 `changes.md`）。

### Step 6 — 看图自检

打开 `$O/diagram.png` 按 `reference/quality_checklist.md` 检查：

1. 每个实体在正确区室；基因斜体、蛋白正体；跨膜受体在膜内；复合物/家族形状对；
2. 每条相互作用的**起点/终点/类型/端点**正确（激活→箭头、抑制→T、磷酸化→P、结合→双向、
   跨膜转运跨区室），方向没反（X 抑制 Y 不能画成 Y 抑制 X）；
3. 反馈环路回到正确实体；推断/弱证据边显示为点线/虚线并出现在图例；
4. 图例项与图面一致；数据编码颜色/大小与数值范围一致；没有边穿节点文字、标签重叠、
   元素出界；
5. 区室顺序从胞外到核正确；`landscape`/`portrait` 与任务要求一致。

有问题改 `canonical.json`（entity 顺序、区室、sublabel、kind、style、evidence_level）后
重跑 Step 4–5；不要手改 PNG。不能看图时用 `layout_report.json` 对账实体/边数与路径，
并在 `changes.md` 写「未做人工目视验证」。

### Step 7 — 交付门禁

可选写 `/app/work/changes_spec.json`（`summary`、`actions`、`limitations`）。然后：

```bash
python3 "$SKILL/scripts/finalize.py" --input "$IN" --work "$W" --output "$O"
```

产出：

- `changes.md`：区室表、实体表（类型/区室/物种/跨膜/ID 来源/证据）、相互作用表（类型/
  线型/证据等级/标签/来源）、图例与数据编码、版面/导出参数、字体（含斜体）、校验结果、
  不确定性、版本与人工确认。
- `content_map.json` + `result.json.content_map`：每个实体/相互作用的来源+摘录+类型+区室。
- `compliance_checks.json` + `result.json.compliance_checks`：SVG 可解析/命名组数/图层/
  metadata、PNG 非空白/尺寸、PDF 有效、校验 ok、引用数、图例数、编码数、跨膜实体、
  斜体基因、证据等级。
- `result.json`：`case_id`、`status`、契约文件字段、契约结果字段（`editable_source`/
  `export_artifact`/`content_map`/`compliance_checks`/`exceptions` 等）、`checks`、
  `sources`、`exceptions`、`files`（sha256）。
- 门禁：必需文件存在非空；SVG 可解析且 `entity-*`/`interaction-*` 组数=canonical、含
  metadata 与 `layer-*`；PNG 合法非空白且不小于 300px；PDF `%PDF` 头；layout 计数一致；
  `validation_report.ok` 为真。

**`RESULT: PASS` 才交付**；`FAIL` 按 `FAIL:` 逐条修。注意：机制图的 `portrait` 指
「区室上下堆叠」，画布可能是横向的（多个实体排一行），门禁不强制高>宽。

## 异常处理

| 情况 | 处理 |
|---|---|
| 材料是扫描版 PDF 无文本层 | `extractor=pdf-no-text-layer`；用运行时 OCR/看图工具读；读不到的写 `uncertainties`，不凭常识补造 |
| 材料只写「X 调控 Y」未说激活/抑制 | 不猜：`kind: other` 或省略该边并在 `uncertainties` 记录待确认；或标 `evidence_level: inferred` 并用虚线；绝不硬画成 activation/inhibition |
| 基因与蛋白同名（TP53/p53） | 实体 `label` 唯一：基因 `TP53`（斜体），蛋白 `p53 protein`；写清 `entity_type` 与 `sublabel` |
| 同名但不同物种 | 用物种前缀（`human EGFR` vs `mouse Egfr`）或分图；实体标签唯一 |
| 同一分子跨区室（ERK → 核内 p-ERK） | 两个实体（`ERK` 胞质 / `p-ERK` 核内）+ `transport` 边；或 `sublabel` 写清，并在 `uncertainties` 说明 |
| 受体跨膜但材料没明说位置 | 用 `sublabel`/`evidence` 写「跨膜受体」的原文；无依据时放膜区室并在 `uncertainties` 标「定位按权威命名」 |
| 复合物/家族成员未列出 | `entity_type: complex/family`，成员写进 `sublabel`；不虚构成员列表 |
| 区室缺失 | 只建材料里出现的区室；没有分区就一个 `cytoplasm` 带；不要凭空加细胞核 |
| 边/节点太密 | 拆图或调整 `entities` 顺序（上游在前）；增加区室；在 `changes.md` 说明 |
| 字体缺失 | 设 `SCI_FIG_CJK_FONT`/`SCI_FIG_CJK_FONT_BOLD`；斜体不可得时 SVG 用 `font-style="italic"`，PNG 用可用的 italic 变体或说明降级 |
| 无 Pillow | SVG 仍写出；用 rsvg-convert/inkscape/chromium 转 PNG/PDF；`finalize` 缺 PNG 会 FAIL，把替代文件命名为 `diagram.png` 后再跑 |
| 无 PDF 转换器 | Pillow 300dpi 光栅 PDF；两者都不可用则交 SVG+PNG，标 partial 并写明 |
| 契约是结果字段列表/字段→说明 | `finalize.py` 自动填 `editable_source`/`export_artifact`/`content_map`/`compliance_checks`/`exceptions` 等；未知字段写 `null` 并列 `unmapped_result_fields` |
| 时间不够 | 先跑 render+finalize 保住 SVG/PNG/result.json（status 可能 partial），再迭代 |

## 环境降级

- 主路径 Python 3 + Pillow；字体探测 Noto/Source Han/Droid/文泉驿/Arial Unicode/STHeiti
  等 + `fc-list`；斜体优先 `Arial Italic`/`DejaVuSans-Oblique` 等，找不到时 PNG 用正体、
  SVG 保留 italic 属性。
- PDF：cairosvg → rsvg-convert → inkscape → Pillow 光栅，顺序自动选。
- 脚本只读 `/input`，不联网；中间产物在 `/app/work`。

## 限制

- 布局为「区室带 + 带内顺序 + 正交布线」，不做力导向；实体很多的区室会变宽（机制图
  `portrait` 的区室自上而下堆叠，画布可横可竖）。
- 只表达 `canonical.json` 的内容；材料没写的相互作用不会出现。
- 复合物内部亚基结构、翻译后修饰位点（残基编号）只在 `sublabel`/`label` 中文字表达，
  不画原子级结构。
- PDF 无矢量转换器时是 300dpi 光栅（文字不可选）；SVG 始终可编辑矢量源。
- 不做统计推断/显著性或实验方案判断；不替输入的科学结论背书。
- 隐藏案例未本地复现；`examples/` 为**合成自检样例**，不代表正式结果。

## 示例与文件地图

- `examples/synthetic_case/paper.md`：合成 EGFR–MAPK 机制材料（12 实体/13 相互作用/
  4 区室/推断反馈/表达量）；`case.json`（结果字段列表契约）；`canonical.json`；
  `task.md`。
- `examples/example_output/`：合成样例的 `diagram.svg/png/pdf`、`changes.md`、
  `result.json`、`content_map.json`、`compliance_checks.json`、`canonical.json`、
  `validation_report.json`（**示意输出，非正式案例结果**）。
- `reference/canonical_model.md`、`reference/semantics_and_style.md`、
  `reference/input_contract.md`、`reference/quality_checklist.md`。
- `scripts/probe_env.py`、`read_case.py`、`extract_mechanism.py`、
  `validate_mechanism.py`、`render_mechanism.py`、`finalize.py`、`selfcheck.py`、
  `figlib.py`、`core.py`。
- 一键自检（合成样例 + 11 个反例门禁 + 确定性 + landscape 渲染）：

```bash
python3 /skills/weekly-skill/scripts/selfcheck.py --work /app/work/selfcheck
```

## 最短落地顺序

```bash
SKILL=/skills/weekly-skill; W=/app/work; O=/app/output; IN=/input
python3 "$SKILL/scripts/probe_env.py" --work "$W"
python3 "$SKILL/scripts/read_case.py" --input "$IN" --work "$W"
python3 "$SKILL/scripts/extract_mechanism.py" --input "$IN" --work "$W" --write-skeleton
# 读 canonical.draft.json + task.md + 材料；核对实体/区室/作用方向后写 $W/canonical.json
python3 "$SKILL/scripts/validate_mechanism.py" --canonical "$W/canonical.json" --input "$IN" --work "$W"
python3 "$SKILL/scripts/render_mechanism.py" --canonical "$W/canonical.json" \
  --out-svg "$O/diagram.svg" --out-png "$O/diagram.png" --out-pdf "$O/diagram.pdf" \
  --report "$W/layout_report.json"
# 打开 $O/diagram.png 逐项目检；有问题改 canonical 重跑
python3 "$SKILL/scripts/finalize.py" --input "$IN" --work "$W" --output "$O"
```
