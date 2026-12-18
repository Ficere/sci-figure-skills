---
name: apparatus-route-diagram
description: 从实验材料（装置清单/装配说明/工艺步骤/技术路线）抽取实体与连接，生成可编辑分层 SVG 源文件并导出 PNG/PDF 的科研装置图、流程图与技术路线图；每个节点/边都带 file#Lx 来源与原文摘录，图例与数据编码自洽。适用于「画实验装置图」「画技术路线图」「把步骤/管路描述变成流程图」「apparatus setup diagram」「technical route / workflow diagram」「生成可编辑 SVG 并导出 PNG/PDF」等请求。
---

# 实验装置图与技术路线图（可编辑源文件 + 导出门禁）

把一份实验材料变成一张**实体可追溯、连接方向正确、图例自洽、别人能打开改字再导出**
的装置图 / 流程图 / 技术路线图。核心做法：先做**结构化中间表示**（`canonical.json`，
单一事实源），再确定性布局渲染出**分层 SVG**，同一份绘制指令同时出 PNG 与 PDF，最后
逐项校验交付物。不依赖生图模型「凭印象画图」。

## 何时使用

触发：「根据装置清单/装配说明画装置图」「把这段工艺描述变成带编号的流程图」
「按这份技术路线画阶段-里程碑图」「输出可编辑 SVG + PNG/PDF」「draw an experimental
apparatus/technical route diagram and keep an editable source」。

不适用（换别的流程）：只改一张已有图的颜色/文字（局部编辑）；只做数值统计/曲线重绘
（数据分析）；需要判断实验方案本身是否科学合理（本 Skill 只忠实表达输入，不替输入背书）；
需要照片级写实 3D 装置图。

## 硬不变量（任何一步都不能破）

1. **只用输入材料里的实体与连接**：节点、边、数值、标签都来自 `/input` 下的源文件；
   不新增部件/步骤/管路，不把「没写」画成「有」；不确定的写进 `uncertainties` 并在图上
   「待确认」脚注和 `changes.md` 标注。
2. **每个节点和每条边都有来源**：`source` / `source_ref` 写成 `文件名#L行号`，
   `evidence` 写源文摘录（可跨行用 `...`）。`validate_canonical.py` 会回读源文件核对摘录。
3. **方向与语义必须对**：物料从哪流到哪、哪个是入口/出口、返工回到哪一步，都要和原文
   一致；技术路线的回退/回流边必须显式标 `kind: feedback`（或 control/inhibit），
   不能画成普通前进箭头。
4. **不删内容腾空间**：标签换行/缩字号，节点/边/图例一个不少。
5. **三层交付都要真**：可编辑 `diagram.svg`（分层 + 命名组 + 内嵌 metadata）、
   真实 `diagram.png`、真实 `diagram.pdf`，外加 `changes.md` 来源/修改记录与
   `result.json`（`case_id` + `output_contract` 全字段）。
6. **不伪造环境能力**：没有字体/渲染器/PDF 转换器时按「环境降级」如实报告。

## 运行契约

- 输入：`/input/case.json`、`/input/task.md`，以及 `/input` 下的材料（`.md/.txt/.json/
  .csv/.yaml/.docx/.pdf` 等，可能分散在子目录）。先读 `case.json` 的 `output_contract`
  确认要交哪些文件、叫什么名字；`output_contract` 可能不存在或命名不同——`read_case.py`
  会统一归一成 `contract.json`，`finalize.py` 按契约生成别名文件并在 `result.json` 里
  回填字段。**同族运行时的 `output_contract` 也可能是「结果字段名列表」**（如
  `["case_id","status","editable_source","export_artifact","content_map","compliance_checks",
  "exceptions"]`）或字段→说明的字典：此时 `read_case.py` 把它们放进
  `output_contract_result_fields`，`finalize.py` 仍产出 `diagram.svg`/`diagram.png`/
  `diagram.pdf`/`content_map.json`/`compliance_checks.json`，并在 `result.json` 填入
  `editable_source`（SVG 路径）、`export_artifact`（PNG 路径）、`content_map`（每个
  实体/边→来源+摘录+类型+分区+图例/编码）、`compliance_checks`（SVG/PNG/PDF/图层/命名组/
  校验/引用/图例/编码等检查项）、`exceptions`（不确定性+限制+门禁问题）；未知字段写
  `null` 并列 `unmapped_result_fields`。运行时若存在 `artifacts/figure-workorder.json`
  等 workorder，`read_case.py` 会一并解析并记录。
- 输出：`/app/output/`（`diagram.svg`、`diagram.png`、`diagram.pdf`、`changes.md`、
  `result.json`，以及契约要求的文件名）。
- 工作目录：`/app/work/`（中间产物：`canonical.json`、`extracted.json`、
  `validation_report.json`、`layout_report.json`、`env_report.json`、`materials_text/`）。
- Skill 目录：`/skills/weekly-skill/`（平台挂载）。
- 预算：64 次模型请求 / 900 秒 / 单次 16384 tokens。脚本只依赖 Python 3 标准库；渲染用
  Pillow（首选），缺 Pillow 时仍会写出 SVG。**每一步先落盘再继续，保证中途中断也有
  `diagram.svg` + 部分结果。**

## 工作流（按顺序；每步都可独立重跑）

```bash
SKILL=/skills/weekly-skill; W=/app/work; O=/app/output; IN=/input
mkdir -p "$W" "$O"
```

### Step 0 — 侦察环境（5 秒）

```bash
python3 "$SKILL/scripts/probe_env.py" --work "$W"
```

记下 `png route`、`pdf route`、`CJK font`。没有 CJK 字体时不要硬画出方块：见「环境降级」。

### Step 1 — 读题 + 清点输入

```bash
python3 "$SKILL/scripts/read_case.py" --input "$IN" --work "$W"
```

产出 `case_digest.json`（`case_id`、契约、材料清单+sha256、`task.md` 摘要、任务信号）与
`contract.json`。**完整读 `/input/task.md`**（不要只看摘要）和 `case.json` 里的任务说明、
`output_contract`、约束（版面方向、必须包含的要素、命名）。材料是 PDF 时确认有的文本层，
`materials_text/` 里保留了每个可读文件的纯文本（带行号可对照）。

### Step 2 — 抽取候选（结构化中间表示）

```bash
python3 "$SKILL/scripts/extract_materials.py" --input "$IN" --work "$W" --write-skeleton
```

产出 `extracted.json`（候选节点/边/分区/数字，均带 `file#Lx` 与摘录）和
`canonical.draft.json`。**草稿只是线索**：启发式会把每个含设备词的句子/编号行都当节点，
必须逐条对照 `materials_text/<file>.txt` 或原文件确认。抽取规则：

| 材料里的写法 | canonical 里的落点 |
|---|---|
| 装置清单条目（含「泵/阀/柱/检测器/培养箱…」或英文 pump/valve/column…） | `nodes`，`kind: device`（物料/样品容器用 `material`/`sample`） |
| 「步骤 1 / 1) / 第一部分 / Step N」 | `nodes`，`kind: step` |
| 「阶段 / 里程碑 / Phase / WP / 任务」 | `zones`（阶段按 `order` 排序）+ 其下任务 `step`、交付物 `output` |
| 「A 经 B 接入 C / A 出口流入 C / A → B」 | `edges`，`kind: flow`，`source_ref` 指向该句 |
| 「废液/排空/排放」 | `kind: waste`（虚线） |
| 「若…则返回/重新/复测/回退」 | 判定节点 `decision` + 回退边 `kind: feedback` |
| 「判定/合格/阈值」 | `kind: decision` 或 `step`，阈值写进 `sublabel` |
| 数值+单位（流量、温度、时长、通道数、评分） | 节点 `sublabel`/`value`+`unit` 或 `data_encoding`，**不得改动数字** |

### Step 3 — 写 `canonical.json`（本 Skill 的单一事实源）

schema 与字段释义见 `reference/canonical_model.md`，图元/线型/配色规则见
`reference/layout_and_style.md`。最小要求：

- `case_id`（抄 `case_digest.json`）、`diagram_type`（`apparatus` / `route` / `hybrid`）、
  `title`、`layout.orientation`（`landscape` 表示从左到右的流程；`portrait` 表示从上到下
  的路线。`task.md` 没写就按材料形态选，并在 `changes.md` 说明）。
- `zones`：装置图按功能段分区（进样/反应/检测/收集…），路线图按阶段分区；有
  `order`。没有分区也可以不写（渲染器自动按每 5 个节点分群，不声称语义）。
- `nodes`：`id`、`label`、`kind`、`zone`、`sublabel`、`ports{in,out}`、`source`、
  `evidence`。装置图上把接口写进 `ports`（如 `{"in":"样品入口","out":"泵出口"}`）。
- `edges`：`id`、`source`、`target`、`kind`、`style`、`label`、`source_ref`、`evidence`。
  `style` 省略时按 `kind` 映射（flow→实线箭头，inhibit→T 形，feedback/data/waste→虚线）。
- `legend`：至少覆盖用到的**节点类型**与**边类型**；每个图例项 `{key, label, kind}`，
  `label` 写人话说明（例如「物料流（实线箭头）」）。未覆盖的已知类型会被渲染器按默认
  语义补齐并记录在 `layout_report.legend_auto_filled`，但**显式写全更好**。
- `data_encoding`：只有材料里真有数值映射时才写，`channel` ∈ `node_size|edge_width|
  node_color|edge_color`，`mapping` 是 `{key, value}` 列表（`key` 为节点/边 id），
  数值必须来自输入。图例会自动加「节点大小/连线粗细 ← 数值范围」说明。
- `uncertainties`：材料缺口/冲突/无法核对的项（会印在图上「待确认」脚注与
  `changes.md`）；`provenance`：抽取/人工确认/改写的记录。
- 需要保持输入里的排布/编号时，按 `zones.order` 和节点在 `nodes` 里的顺序排（同一分区内
  节点按数组顺序自上而下/自左而右）。

### Step 4 — 校验内容模型

```bash
python3 "$SKILL/scripts/validate_canonical.py" \
  --canonical "$W/canonical.json" --input "$IN" --work "$W"
```

必须 `RESULT: PASS`。它会拦截：重复/缺失 id、悬空边、未知 kind/style、没有来源的节点/边、
**摘录与 cited 行对不上**（防止编造）、技术路线里未标 feedback 的倒流边、没有 feedback
边的环、图例未覆盖、编码引用了不存在的节点/边。警告（如数字未在来源行出现）也会写入
`validation_report.json`，请逐条看并修。

> 材料确实没有某个信息时：把 `source` 写成 `unspecified`（不是编一行假来源），把缺口
> 写进 `uncertainties`；`validate_canonical.py` 会在非 draft 模式下拦下
> `unspecified`，此时用 `--no-provenance` 显式放行并在 `changes.md` 的「不确定性」里
> 保留原话。不要为了过门禁去造引用。

### Step 5 — 渲染 SVG + PNG + PDF

```bash
python3 "$SKILL/scripts/render_diagram.py" \
  --canonical "$W/canonical.json" \
  --out-svg "$O/diagram.svg" --out-png "$O/diagram.png" --out-pdf "$O/diagram.pdf" \
  --report "$W/layout_report.json"
```

渲染器做的事（确定性，同输入同字节）：

- **版面**：分区沿流程轴排成列/行（landscape 从左到右，portrait 从上到下），分区内节点
  堆叠；标题/副标题在顶，图例在底，脚注在图例下。
- **节点图元**：设备=圆角框+顶部色条+入/出口圆点；步骤=圆角框；判定=黄框；输出=双线框；
  物料/样品=椭圆；阶段=内虚线框。文字自动换行/缩字号（不删字），`sublabel`、`ports`、
  `value` 逐行居中。
- **连线**：相邻分区走分区之间的走廊；同分区相邻节点走短连接线（方向由前到后）；同分区
  不相邻与跨多分区走低侧专用通道；回退/回流/自环走高侧专用通道——每条边独占 lane，
  正交折线，箭头类型按 `kind/style`（→、⊣、双向、虚线）。
- **标签**：放在最长的主轴线段旁（水平线标签在上方、竖直线标签在右侧），白底避免压线，
  自动夹取到画布内。
- **图例**：节点类型、边类型（按真实线型/颜色画的样例）、数据编码范围一起排版换行。
- **SVG 结构**：`<metadata id="diagram-provenance">` 内嵌全部节点/边/来源；图层
  `layer-zones`、`layer-edges`、`layer-nodes`、`layer-legend`、`layer-annotations`；
  每个节点 `<g id="node-<id>" data-kind data-source data-evidence>`，每条边
  `<g id="edge-<id>" data-source data-target data-kind data-style data-source-ref>`。
  改一个标签只需改对应 `<text>` / `canonical.json` 后重渲染。
- **分辨率**：画布窄于 1500px 时自动 2× 输出（`layout_report.png_scale`），PNG 至少
  1500px 宽、保持比例；SVG 是矢量，缩放到印刷尺寸不糊。
- **PDF**：有 cairosvg / rsvg-convert / inkscape 时用矢量导出；否则用 Pillow 把 PNG 以
  300dpi 嵌入 PDF（`layout_report.pdf_vector=false`，`changes.md` 会写明）。两种都是能
  打开的真 PDF；矢量优先。

### Step 6 — 看图自检（不能跳过）

能看图就**打开 `$O/diagram.png` 实际看**，按 `reference/quality_checklist.md` 逐项过：

1. 每个节点都在、标签完整、没有裁切/重叠；`sublabel` 与数值对得上原文；
2. 每条边的**起点、终点、方向、线型**与 `canonical.json` 一致；回退边回到正确阶段；
3. 没有边穿过节点文字、标签压住别的标签、元素跑到画布外；
4. 图例里每一项都在图里真实出现，颜色/线型与图形一致；数据编码说明的范围和映射一致；
5. 版面方向符合 `task.md`/`output_contract` 要求。

发现问题改 `canonical.json`（必要时调 `layout.orientation`、分区顺序、`sublabel`、
`style`/`kind`）后重跑 Step 4–5；**不要手改 PNG**。不能看图时，用
`layout_report.json` 对账节点数/边数/路径点、用 `validation_report.json` 对账引用，并在
`changes.md` 写「未做人工目视验证」。

### Step 7 — 写变更说明 + 交付门禁

可选写 `/app/work/changes_spec.json`：

```json
{"summary": "一句话总结", "actions": ["人工确认了…", "补齐了…"],
 "limitations": "未做人工目视/字体缺失降级…"}
```

```bash
python3 "$SKILL/scripts/finalize.py" \
  --input "$IN" --work "$W" --output "$O"
```

`finalize.py` 会：

1. 读 `case.json` 的 `output_contract`（文件路径 / 结果字段列表 / 字段→说明均可），把
   `diagram.svg/png/pdf/changes.md` 复制成契约要求的文件名（如 `figure.svg`、
   `source_record.md`），生成 `content_map.json` 与 `compliance_checks.json`，并在
   `result.json` 回填文件字段与结果字段（`editable_source`、`export_artifact`、
   `content_map`、`compliance_checks`、`exceptions` 等）；
2. 生成 `changes.md`（实体表、连接表、图例、数据编码、版面/导出参数、字体、校验结果、
   不确定性、版本与人工确认）；
3. 做门禁：必需文件存在非空、SVG 可解析且 `node-*`/`edge-*` 组数与 canonical 一致、
   含 `<metadata>` 与 `layer-*`、PNG 合法非空白且方向一致且不小于 300px、PDF 以 `%PDF`
   开头、`layout_report` 计数一致、`validation_report.ok` 为真；
4. 写 `result.json`：`case_id`、`status`（completed/partial）、契约字段、`checks`、
   `sources`、`uncertainties`、`files`（每个交付文件 bytes+sha256）。

**`RESULT: PASS` 才交付**。`FAIL` 按打印的 `FAIL:` 逐条修（缺文件/方向错/校验没过）。

## 异常处理表

| 情况 | 处理 |
|---|---|
| `case.json` 缺失或没有 `output_contract` | `read_case.py` 仍清点材料；`finalize.py` 用默认契约（diagram.svg/png/pdf/changes.md）；在 `changes.md` 说明 |
| `output_contract` 命名不同/嵌套 | `core.normalize_contract` 统一成 `{field:{value,required}}`；`finalize.py` 生成别名文件并回填 |
| 材料是扫描版 PDF、没有文本层 | `read_case` 的 `extractor=pdf-no-text-layer`；逐页用运行时 OCR/看图工具读；无法读的写进 `uncertainties`；不要凭领域常识补造 |
| 装置/步骤文本自相矛盾（数量、顺序） | 不擅自合并：保留有来源的一版，把冲突写进 `uncertainties` 并在图上「待确认」；`changes.md` 列两种说法与出处 |
| 接口/方向没写清 | 节点 `ports` 留空或标「未知」，边不猜方向；放入 `uncertainties` |
| 材料里没有分区/阶段 | 不写 `zones`，渲染器按每 5 个节点分群（不声称语义）；或按材料里真实的标题建 `zones` |
| 节点太多导致拥挤 | 拆成多个分区；用 `sublabel` 而不是加长 `label`；仍拥挤时在 `changes.md` 说明并优先保留全部元素 |
| 无 Pillow | SVG 仍会写出；`render_diagram` 返回 `RESULT: PARTIAL`；用系统 `rsvg-convert`/`inkscape`/`chromium` 把 SVG 转 PNG，PDF 用同一转换器；`finalize` 会因缺 PNG 报 FAIL——把替代文件命名为 `diagram.png` 后再跑 `finalize` |
| 无 CJK 字体 | 设 `SCI_FIG_CJK_FONT=/path/to/font.ttf`（`figlib.find_font` 会用）；或用运行时生图/排版工具按 `canonical.json` 重画；`changes.md` 写明降级 |
| 无 PDF 转换器 | Pillow 300dpi 光栅 PDF 兜底（`pdf_vector=false`）；两者都不可用则保留 SVG+PNG，`result.json` 标 `partial` 并说明 |
| 校验报「摘录找不到」 | 打开 `materials_text/<file>.txt` 核对行号，改 `source`/`evidence` 到真实行；**不要删掉来源字段** |
| 渲染/校验中途时间不够 | 先跑 `render` + `finalize` 保住 `diagram.svg` + PNG + `result.json`（status 可能 partial），再迭代修 `canonical.json` |
| `finalize` 报方向不符 | 改 `layout.orientation`（landscape↔portrait）或调整画布；门禁要求 PNG 高>宽/宽>高与声明一致 |

## 环境降级

- 主路径：Python 3 + Pillow（`FIGLIB` 内置字体探测：Noto/Source Han/Droid/文泉驿/Arial
  Unicode/STHeiti 等常见路径 + `fc-list`）。`probe_env.py` 打印实际命中的字体。
- 手动指定字体：`SCI_FIG_CJK_FONT=/path/to/NotoSansCJKsc-Regular.otf`（可选
  `SCI_FIG_CJK_FONT_BOLD`）。
- PDF：按 `cairosvg → rsvg-convert → inkscape → Pillow 光栅` 顺序自动选；`probe_env.py`
  的 `pdf route` 会显示实际路径。
- 全部脚本只用标准库 + 可选 Pillow / python-docx / pdftotext；不会联网、不会写 `/input`。

## 限制（如实告知）

- 布局是通用分区+堆叠算法，不做力导向/图优化；复杂装置（>30 节点或高度嵌套）可能需要
  人工调分区和节点顺序。
- 图面只表达 `canonical.json` 里的内容；输入材料没有的部件/步骤/连接不会凭空出现。
- PDF 在无矢量转换器时是 300dpi 光栅 PDF（可打开、可打印，文字不可选中）；SVG 始终是
  可编辑矢量源。需要 PDF 内文字可编辑时安装 cairosvg 或 rsvg-convert 后重跑。
- 不判断实验方案本身的科学合理性，也不做数据拟合/统计推断。
- 平台隐藏案例未在本地复现；`examples/` 里的输入/输出均为**合成自检样例**，不代表正式
  案例。

## 示例与文件地图

- `examples/synthetic_case/`：合成装置清单 `apparatus.md`、合成技术路线 `route.md`、
  两个 `case_*.json` + 对应 `canonical_*.json`（可直接重跑复现）。
- `examples/example_output/{apparatus,route}/`：合成样例的 `diagram.svg`、`diagram.png`、
  `diagram.pdf`、`changes.md`、`result.json`、`canonical.json`、`validation_report.json`
  （**示意输出，非正式案例结果**）。
- `reference/canonical_model.md`：schema 与字段规则；`reference/layout_and_style.md`：
  图元/线型/配色/图例/编码规则；`reference/input_contract.md`：输入/输出/命名约定；
  `reference/quality_checklist.md`：逐项自检清单（对应题面六类要素与评分维度）。
- `scripts/probe_env.py`、`read_case.py`、`extract_materials.py`、`validate_canonical.py`、
  `render_diagram.py`、`finalize.py`、`selfcheck.py`、`figlib.py`、`core.py`。
- 一键自检（合成样例 + 7 个反例门禁 + 确定性）：

```bash
python3 /skills/weekly-skill/scripts/selfcheck.py --work /app/work/selfcheck
```

## 最短落地顺序（复制粘贴版）

```bash
SKILL=/skills/weekly-skill; W=/app/work; O=/app/output; IN=/input
python3 "$SKILL/scripts/probe_env.py" --work "$W"
python3 "$SKILL/scripts/read_case.py" --input "$IN" --work "$W"
python3 "$SKILL/scripts/extract_materials.py" --input "$IN" --work "$W" --write-skeleton
# 读 canonical.draft.json + task.md + 材料，写 $W/canonical.json
python3 "$SKILL/scripts/validate_canonical.py" --canonical "$W/canonical.json" --input "$IN" --work "$W"
python3 "$SKILL/scripts/render_diagram.py" --canonical "$W/canonical.json" \
  --out-svg "$O/diagram.svg" --out-png "$O/diagram.png" --out-pdf "$O/diagram.pdf" \
  --report "$W/layout_report.json"
# 打开 $O/diagram.png 逐项目检；有问题改 canonical 重跑
python3 "$SKILL/scripts/finalize.py" --input "$IN" --work "$W" --output "$O"
# 看到 RESULT: PASS 后，把 $O 下的产物作为最终结果
```
