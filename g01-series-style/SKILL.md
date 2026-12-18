---
name: series-figure-style-unifier
description: 为科研系列图（流程图/机制图/实验流程示意图）统一素材与风格：读取 series_*.svg、style.json、assets_map.json 与 terms.csv，把各图的配色、字体、字号、线宽归一到参考样式，按对象替换/插入指定素材图标，保留原有科学内容、标签、版面方向与节点结构，交付可编辑 SVG、PNG 预览、可复用样式配置与素材映射；新增或替换图稿时沿用已确认规则（科研绘图 G01 系列图的素材与风格统一，series figure style unification, reuse figure assets, consistent palette/fonts/icons across figures, relayout-free restyle）。
---

# 系列图的素材与风格统一：先立规则，再逐图归一，最后可复用

同一套系列图里，同类对象在不同图里颜色、字体、线宽各画各的，新增一张图又要重来一遍。
本 Skill 的做法不是重新画图，而是：**从 `style.json` 与全部图稿中提炼一份可复核的
`style_config.json`（调色板、字体、字号刻度、线宽、背景）**，对每张 SVG **只改表现属性**并
就地替换/插入 `assets_map.json` 指定的素材图标，**保留原有文字标签、几何位置、版面方向与
元素结构**；最后渲染 PNG 预览、逐项校验，并用同一份配置把新图接进来（`upsert_figure.py`）。

## 何时使用

- 输入是一组 `series_*.svg`（或 figure_*.svg）+ `style.json`（参考视觉要求），要求统一配色/字体/
  图标/线宽；可能有 `assets_map.json` + 素材 SVG（sample_tube/incubator/plate_reader…）与
  `terms.csv`（术语规范写法）。
- 要求「新增/替换一张图时继续沿用已经确认的素材与样式规则」。
- 英译触发词：unify style across a series of scientific figures, reuse figure assets/icons,
  consistent palette/fonts/stroke across figures, restyle figures without redrawing.
- **不要用**：需要重新设计科学内容、增删节点或改科学关系；需要把栅格图/照片做风格迁移；只需
  修一个拼写；要生成全新图（本 Skill 不凭空造科学内容，只归一与复用）。

## 不变量（任何一步都不能破）

1. **科学内容只来自输入**：不改写、不删减、不新增文字标签与数值；唯一允许的文字变化是
   `terms.csv` 明确给出的 variant→canonical 替换。不重新生成图稿内容。
2. **方向与结构保留**：每张图的画布宽高方向（横/竖）不变，元素位置/大小/分组/事件不变；
   只改 `fill/stroke/stop-color`、`font-family`、`font-size`、`stroke-width`、`background` 与
   占位元素→素材的替换。画布只在"素材无任何占位可放"时才允许追加图标条（会告警并记录）。
3. **样式有唯一来源**：`style_config.json`（来自 `style.json` + 全系列观察）是唯一事实源；
   非中性色映射到调色板最近色，字体统一为规范字体，字号/线宽按规范刻度取整；中性灰/黑/白
   离调色板较远时保留以保证可读性。
4. **素材按映射用对**：`assets_map.json` 指定的每个对象/素材/数量/目标图都要在对应图中出现
   （就地替换占位，或按对象/标签匹配），未用到会报 `E_ASSET_NOT_USED`；不臆造素材。
5. **交付真实产物**：每张图输出**可编辑 SVG** + **PNG 预览**；另交可复用的 `style_config.json`、
   `asset_mapping.json`、`change_log.json`、`figure_manifest.json` 与 `result.json`（含 `case_id`
   与 `output_contract` 每个字段）。`finalize.py` 必须 `PASS` 才组装。

## 运行契约（以 `/input/case.json` 为准）

- Skill 挂载 `/skills/weekly-skill`；输入 `/input`（`case.json` + `task.md` + 图稿/样式/素材）；
  工作目录 `/app/work`；输出 `/app/output`。
- 输入常见布局（本 family 的公开清单）：`inputs/series/series_a.svg`、`series_b.svg`…，
  `inputs/series/style.json`；有素材的案例另有 `assets_map.json` 与
  `sample_tube.svg`/`incubator.svg`/`plate_reader.svg`；有术语的案例另有 `terms.csv`。
  `read_case.py` 会自动识别，也可用 `work/case_overrides.json` 指定
  `{"figures":[...],"assets":[...],"style":"...","assets_map":"...","terms":"..."}`。
- 输出（`/app/output`）：`<figure>.svg`、`<figure>.png`（每图一份，名字沿用输入图名）、
  `style_config.json`、`asset_mapping.json`、`terminology.json`、`figure_manifest.json`、
  `change_log.json`、`audit_report.md`、`validation.json`、`result.json`。
- 预算：64 次模型请求、900 秒；资源 ≤50 个 UTF-8 文本文件、单文件 ≤500KB、总计 ≤2MB；提交包
  只收文本（.md/.txt/.json/.yaml/.csv/.svg/.py…），**不要**在 Skill 包里放 png/pdf。
- 依赖：Python 3 标准库；PNG 预览按级联尝试 `cairosvg` → `rsvg-convert` → `inkscape` →
  `resvg` → ImageMagick → **内置 Pillow 光栅器**（需 Pillow）。都没有时仍输出 SVG，并在
  `result.json` 与 `change_log.json` 如实标 `preview: none`（不伪造 PNG）。

## 工作流（按顺序执行，不要跳步）

```bash
SKILL=/skills/weekly-skill; W=/app/work; O=/app/output
mkdir -p "$W" "$O"
```

### Step 0 — 环境探测

```bash
python3 "$SKILL/scripts/probe_env.py" --work "$W"
```

记下 `render_routes` / `primary_route` / `cjk_fonts`。若 `primary_route` 是 `none`，后面
`finalize.py` 会告警 `W_NO_RASTERIZER` 并只交 SVG；此时可尝试 `pip install pillow`（若允许）
或用 harness 自带的图像/渲染工具把 `<work>/normalized/<name>.svg` 转成 PNG 放到
`/app/output/<name>.png`，并在 `result.json` 如实说明。

### Step 1 — 读题与发现文件

```bash
python3 "$SKILL/scripts/read_case.py" --input /input --work "$W"
```

- 输出 `$W/case_brief.json`：`case_id`、`output_contract`、`figures`、`assets`、`style`、
  `assets_map`、`terms`、`task_md`、各文件 sha256。
- **通读 `/input/task.md` 与 `$W/case_brief.json`**。确认 `figures`/`assets` 分类对；
  若发现漏/多（例如某个 SVG 其实是素材、figure 名不在 `series_*`），写
  `$W/case_overrides.json` 后重跑 Step 1。确认 `style`/`assets_map`/`terms` 是否为空。
- 输出契约若与本 Skill 的默认产物名不同，不要改产物名；`result.json` 会自动把合同字段映射到
  对应产物（未知字段可在 `$W/attachments.json` 覆盖）。

### Step 2 — 清点每张图（事实底稿）

```bash
python3 "$SKILL/scripts/svg_inventory.py" --work "$W"
```

读 `$W/inventory.md`：每张图的 canvas、用到的颜色（归一为 `#rrggbb`）、字体、字号、线宽、
文字标签、id/class/data-*、是否含 image/use/defs/渐变/剪裁等。**这是后续判断"哪些不一致、
哪些是科学内容"的依据**；不要跳过直接跑归一。

### Step 3 — 生成规范样式配置

```bash
python3 "$SKILL/scripts/style_profile.py" --work "$W"
```

读 `$W/style_config.json`：

- `palette[]` / `palette_hex`：来自 `style.json` 的颜色（role 为键路径）。`style.json` 没有颜色时
  退化为「第一张图的颜色序」并写明 `palette_source`。
- `fonts.families`、`fonts.sizes`（`style.json` 给了 sizes 才 `size_snap: true`）、
  `stroke_widths`、`background`、`color_direct_map`（显式旧→新映射）。
- `observed`：全系列实际用到的颜色/字体/字号/线宽统计；`unresolved`：缺失项（如无 style 文件、
  无素材映射）。
- 需要人工调整时直接改 `style_config.json`（例如把某个 role 换成别的 hex、补别名），不要改
  输入文件。**修改后重跑 Step 4。**

### Step 4 — 归一化 + 素材替换

```bash
python3 "$SKILL/scripts/apply_style.py" --work "$W"
```

对每张图执行（只改表现属性）：

1. **颜色**：`fill`/`stroke`/`stop-color`/`flood-color`/`color` 与 `style` 属性、`<style>` CSS 规则
   的颜色全部经 `color_direct_map` → 调色板精确匹配 → 最近调色板色（加权 RGB）映射；
   `none`、`url(#渐变)` 不动；中性灰/黑/白距调色板太远（>90）时保留（`color_kept_neutral`）。
2. **字体**：所有声明了 `font-family` 的元素与 CSS 规则改为 `fonts.families[0]`；所有 `<text>`/
   `<tspan>` 显式带上规范字体。
3. **字号**：仅当 `size_snap=true`（`style.json` 给了字号刻度）时把每个字号取整到最近刻度。
4. **线宽**：有 `stroke` 的元素把 `stroke-width`（缺省 1）取整到最近规范线宽（来自 style 或缺省
   取全系列众数）。不改虚线 `stroke-dasharray`、线帽等语义。
5. **背景**：`style.json` 给了 background 时把背景矩形（id/class 含 bg/background，或覆盖整幅
   画布的首个 rect）设为规范背景色。
6. **术语**：`terms.csv` 若表头明确 variant/alias/错误… → canonical/preferred/规范…（或两列里能
   认出变体列），执行 variant→canonical 替换（整标签匹配优先，其次按词边界/子串）；否则当
   **glossary** 处理（不替换）。模式写进 `terminology.json` 与 `changes`。
7. **素材**（有 `assets_map.json` 时）：解析对象→素材→(目标图/数量/位置)，在图中按 id / class /
   `data-object` / `data-asset` / `aria-label` / `inkscape:label` / 文字标签匹配占位：
   - `<g>`：保留组内 `<text>`，把图形子元素替换为缩放适配的素材（保留组 id 与位置）；
   - `<rect>` / `<shape>`：按矩形框替换；
   - `<use>`：按 x/y 替换；
   - `<text>`：保留标签，在标签上方插入素材图标；
   - `count` 大于现有实例：在占位组内并排复制（`duplicated_for_count`）；
   - 没有任何占位可匹配的素材：追加到目标图（或第一张图）底部图标条（会扩展画布并告警
     `W_CANVAS_CHANGED`）；记录在 `changes.assets` 与 `asset_mapping.json`。
   素材内容同样按 palette/font/size/stroke 归一。

输出 `$W/normalized/<name>.svg`、`$W/changes/<name>.json`、`$W/apply_summary.json`。
**看 `apply_summary.json` 的 `asset_unplaced` 与每图 changes**：若某个素材未落位（占位命名不同），
可改输入占位或写 `$W/case_overrides.json`/调整 `assets_map` 的 `target_figure`/`count` 后重跑；
不要手改 normalized 文件（会被下一次 apply 覆盖）。

### Step 5 — 校验 + 预览 + 组装（循环到 PASS）

```bash
python3 "$SKILL/scripts/finalize.py" --work "$W" --output "$O"
```

它重新解析输出并检查：输出存在、调色板、字体、字号刻度、线宽刻度、**原有标签全部保留**
（terms 替换后的等价形式也算保留）、**术语变体不残留**、方向未变、素材是否用到（按对象/目标图/
数量）、PNG 预览非空白。产出 `validation.json`、`audit_report.md`，PASS 后写出
`/app/output` 全部交付物。**按 violations 逐条修复后重跑，直到 `FINALIZE PASS`。**

| 码 | 含义 | 修法 |
|---|---|---|
| `E_OUTPUT_MISSING` | 某图没有归一化 SVG | 先跑 apply_style.py；确认 read_case 的 figures 列表 |
| `E_PALETTE_VIOLATION` | 输出颜色不在调色板且非保留中性色 | 检查是否某处 `style` 属性/CSS 未映射；把该色加入 `style_config.palette` 或修 `color_direct_map` 后重跑 |
| `E_FONT_MISMATCH` / `E_SIZE_MISMATCH` / `E_STROKE_MISMATCH` | 字体/字号/线宽未归一 | 检查 CSS 规则、style 属性、素材内属性；重跑 apply_style（幂等） |
| `E_LABEL_LOST` | 输入标签消失 | 占位组内被替换掉的 `<text>` 需保留（本实现的 `<g>` 替换会保留 text）；若标签在素材内部，另加回原标签 |
| `E_TERM_VARIANT_LEFT` | 术语变体仍在 | terms.csv 表头无法识别时改为 `variant,canonical` 两列；或手工在 `work/case_overrides.json` 指定 terms 文件 |
| `E_ASSET_NOT_USED` | `assets_map` 的对象/素材未出现在（目标）图 | 检查占位 id/class/data-object/标签是否含对象名或素材名；或把 `target_figure` 改成实际图名；或放宽映射 |
| `E_ORIENTATION_CHANGED` | 画布方向变了 | 不要改 viewBox 宽高方向；素材追加条只在必须时扩展 |
| `E_PREVIEW_FAILED` / `E_PREVIEW_BLANK` | 预览失败/空白 | 看 `probe_env` 的 render route；`E_PREVIEW_BLANK` 常因 SVG 全透明或纯白，检查是否丢了内容 |
| `W_CANVAS_CHANGED` / `W_LABEL_ADDED` / `W_PRIMITIVE_DELTA` | 素材条扩展画布/素材自带标签/占位替换 | 正常但要在 `change_log` 与 `result.json` 说明；尽量用占位替换避免追加 |
| `W_ASSET_MISSING_FILE` | `assets_map` 里的文件不存在 | 核对文件名/路径；缺失素材不能伪造 |

### Step 6 — 新增或替换图稿时复用已确认规则

```bash
python3 "$SKILL/scripts/upsert_figure.py" --work "$W" --figure /input/new_series.svg \
    --out "$O" --name series_d            # 已有同名则加 --replace
```

- 读取已确认的 `style_config.json`（+ 原 case 的 terms / assets_map / 素材），在隔离临时目录跑同
  一套 apply_style，产出 `<name>.svg` + `<name>.png`，并做同样的调色板/字体/字号/线宽检查（不
  通过则拒绝写盘）。记录到 `upsert_log.json` 并追加 `figure_manifest.json`。
- **不重新决定样式**：新图只沿用已确认规则；确需改样式时先改 `style_config.json` 并重跑 Step 4/5。
- 若新图有素材占位，其占位命名沿用 `asset_mapping.json` 的 `placeholder_convention_suggestion`。

### Step 7 — 最终自检（30 秒）

1. `validation.json` 为 `PASS`，`/app/output` 有每图的 `.svg` + `.png`、`style_config.json`、
   `asset_mapping.json`、`change_log.json`、`figure_manifest.json`、`result.json`。
2. `result.json` 含 `case_id` 与 `output_contract` 全部键；`figures` 列出所有图稿文件。
3. 打开 1–2 张 PNG 预览（或看 `nonwhite_ratio`）确认文字/素材/配色正常、未丢标签。
4. `change_log.json` 的 `unresolved` 与 `validation.warnings` 都是真实存在的情况，没有虚报。

## 输出契约（`/app/output`）

| 文件 | 内容 |
|---|---|
| `<figure>.svg` | 统一风格后的**可编辑** SVG（原图名；标签/位置/方向保留） |
| `<figure>.png` | 该 SVG 的 PNG 预览（2× 默认，长边 ≤2400） |
| `style_config.json` | 可复用样式配置：palette(role/hex)/fonts/sizes/stroke_widths/background + raw_style + reuse 指引 |
| `asset_mapping.json` | 素材对应关系：object→asset→target_figure/count→instances_by_figure + 占位约定 |
| `terminology.json` | terms.csv 的模式（replace/glossary）、pairs 与 glossary |
| `figure_manifest.json` | 每图 before/after：canvas、颜色、字体、字号、线宽、标签、primitives、assets、sha |
| `change_log.json` | 逐图修改记录（颜色/字体/字号/线宽/术语/素材动作）与 unresolved |
| `audit_report.md` | 校验与覆盖报告（含 violations/warnings/统计） |
| `validation.json` | 机器可读校验结果 |
| `result.json` | `case_id` + `output_contract` 字段 + deliverables + summary + figures + uncertainty |

`result.json` 字段映射：`case_id` 原样；字段名含 figure/image/svg/png/output/deliverable/file →
图稿文件列表（如 `["series_a.svg","series_a.png","series_b.svg","series_b.png"]`）；含 style/theme/
config → `style_config.json`；含 asset/material/icon/map → `asset_mapping.json`；含 term/glossary →
`terminology.json`；含 change/log/audit/validation → 对应文件；其余 → `figure_manifest.json`。
可用 `$W/attachments.json` 覆盖任意合同字段。

## 异常处理

| 情况 | 处置 |
|---|---|
| 无 `style.json` | `style_profile.py` 以第一张图颜色序为 palette（`palette_source: first_figure`），字体取全系列众数；在 `unresolved` 与 `result.json` 说明 |
| `style.json` 结构陌生 | 解析是容错的：任何颜色样字符串成为 token，font/family 值成为 families，数字字号/线宽成为刻度；剩余原样保存在 `raw_style`；必要时手改 `style_config.json` |
| `assets_map.json` 结构陌生 | `assets.py` 支持 `{对象: "文件.svg"}`、`{对象: {asset,label,figure,count}}`、`[{object,asset}]`、`{objects:{...}}`、`{assets:[...]}`、字符串列表；解析不出时退回「素材文件名=对象名」并记录 notes |
| 图中无占位可替换素材 | 追加到底部图标条（可关：`apply_style.py --no-append`），扩展画布并告警；或人工在 `work/case_overrides.json` 之前把占位加进输入图（不改科学内容） |
| `terms.csv` 无法判断方向 | 表头含 variant/alias/错误等 + canonical/preferred/规范等才替换；否则 glossary 模式仅记录 |
| SVG 含 `clipPath`/滤镜/pattern/`foreignObject`/嵌入图片 | 归一保留这些元素；内置光栅器会跳过部分特性（预览近似），SVG 本身仍是可编辑产物；优先用 cairosvg/rsvg-convert 预览 |
| 图稿是栅格 PNG/JPG | `read_case` 会列为 figures，但 `parse_svg` 会失败——本 Skill 只处理 SVG；在 `result.json` 说明并保留原图，必要时用 harness 图像工具；不要伪造 SVG |
| 多图同名不同目录 | 输出用 basename 会冲突——在 `work/case_overrides.json` 里重命名/仅保留需要的图；`figure_manifest` 会记录 input 路径 |
| 无 Pillow/无光栅器 | 输出 SVG + 配置；`finalize` 告警 `W_NO_RASTERIZER`；用 harness 渲染工具补 PNG 并在 `result.json` 如实写 `previews` 的后端 |
| 请求/时间预算紧 | 保证顺序：Step1→3→4→5 PASS 先出全套交付物；再做 Step 6 upsert 与人工看图迭代 |

## 可复用与维护

- `style_config.json` 是跨案例复用的核心：新图直接 `upsert_figure.py` 沿用；换案例只需换输入。
- 规则/约定集中在 `reference/`（风格规则、素材映射、输出契约、质量清单、异常处理）；
  `examples/synthetic_case/` 是合成自检案例（自造图/样式/素材/术语，**非隐藏案例**），
  `examples/example_output/` 为自检产物（**示例**，不是预置答案）。
- 自检：`python3 scripts/selfcheck.py --work /app/work`（需要 Pillow；44 项断言，含 7 个负例、
  新增图 upsert 复用测试、确定性测试）。
- 公开仓库目录见 `GITHUB_URL.txt`。版本 v1.0（与本包脚本/文档一致）。

## 已知限制

- 归一改的是「表现属性」，不重排布局：若原图本身版面混乱或文字重叠，本 Skill 不负责重排。
- 颜色按最近调色板色映射（加权 RGB），可能把两个语义不同但色相接近的颜色合并为一个 token；
  `color_direct_map` 或手改 `style_config` 可纠正。
- 内置 Pillow 光栅器是近似渲染（不支持 clipPath/滤镜/文字旋转/复杂排版）；预览以外部渲染器优先。
- 素材只做缩放适配与就地/图标条放置，不做精细构图；占位命名不规范时需要人工对照
  `asset_mapping.json` 调整。
- 隐藏案例的具体文件布局/字段未知：本包按公开清单（series_*.svg + style.json [+ assets_map +
  assets] [+ terms.csv]）设计并用合成案例验证，**未在隐藏案例上运行**。
