---
name: xrd-figure-audit-repair
description: 对约定双面板模板的 XRD 图稿包（figure.svg、figure.png、data.json、tools/svg2png.py）做自查与修复：依据 data.json 找出并修正峰位标签（含 hkl）、PDF 标准卡片编号、样品名称混淆、图例颜色与曲线不一致等问题，只改错误文本/颜色、不动曲线几何与正确内容；再用包内 svg2png 工具从修复后的 SVG 重新导出 figure.png，输出 issues.json 与 result.json。适用于 XRD 图稿自查修复、peak label 校对、PDF 卡号/图例颜色核对、矢量-位图一致性再导出。
---

# XRD 图稿自查与修复

把「XRD 双面板图稿包 + data.json 真值」变成**错误全部修正、正确内容原样保留、
矢量与位图一致**的交付物：`figure.svg` + `figure.png` + `issues.json` + `result.json`。

核心做法：**以 data.json 为唯一真值**，用确定性解析找出图稿里与真值不符的
峰位标签 / hkl / PDF 卡号 / 样品名 / 图例颜色，只做最小改动（文本内容、颜色属性），
**绝不改动曲线的路径数据与坐标位置**；最后调用包内 `tools/svg2png.py` 重新导出 PNG。

## 何时使用

触发示例：「这个 XRD 双面板图稿的峰位标签/卡号/样品名/图例颜色有问题，按 data.json 检查修复」
「核对 figure.svg 与 data.json，列出问题并修正」「重新导出 figure.png，保证与修复后的 SVG 一致」。

不适用（不要用本 Skill）：自动识别未知物相、Rietveld 精修、晶体结构分析或给出新的材料学结论；
修复任意科研图（仅限约定的双面板 XRD 模板）；修改实验曲线数据或原本正确的数据位置；
把曲线上采样/插值/平滑（严禁）。

## 不变量

1. **只依据 data.json**：每个修改都要能追溯到 data.json 的样品名/颜色/峰位/hkl/卡片/面板
   或图稿中可验证的对应关系（图例顺序、曲线颜色、相邻关系）；不确定的不改，进 `unresolved`。
2. **绝不动曲线几何**：不修改 `<path d>`、坐标点、坐标轴、刻度与曲线位置/线宽；只改
   文本内容与颜色属性。`issues.json.checks.curves_unchanged` 必须为 true。
3. **不误改正确元素**：对没有证据的文本不做"纠正"（例如面板标题、说明文字、轴单位）；
   正确内容保持原样；不报假 issue。`issues.json.summary` 只统计真正发现并修复的问题。
4. **矢量/位图一致**：`figure.png` 必须由**修复后的** `figure.svg` 经包内
   `tools/svg2png.py` 重新生成（不是复制旧 PNG，也不是另画一张）。
5. **如实报告**：找不全/改不了的问题写进 `unresolved` 与 `result.json`，不伪造修复。

## 运行时契约

- 输入（图稿包目录，通常 `/input`）：`figure.svg`、`figure.png`、`data.json`、
  `tools/svg2png.py`；可能还有 `task.md` 或含 `case_id`/`output_contract` 的 `case.json`。
- 脚本调用方式（题目约定，可原样执行）：

```bash
python3 /skills/weekly-skill/scripts/fix_figure.py <图稿包目录> <输出目录>
```

- 输出（第二个参数，通常 `/app/output`）：
  - `figure.svg`：修复后的矢量图
  - `figure.png`：用 `tools/svg2png.py` 从修复后的 SVG 重新导出的位图
  - `issues.json`：逐项问题/修复/核对记录（`issues` 数组 + `summary` + `audit` + `checks`）
  - `result.json`：平台统一约定（`case_id`、`output_contract` 字段、摘要、输出清单）
- Skill 目录 `/skills/weekly-skill`；工作目录 `/app/work`。脚本只用 Python 标准库
  （Pillow/rsvg/inkscape/cairosvg 只在 `tools/svg2png.py` 不可用时作降级光栅器）。

## 工作流（按顺序）

### Step 0 — 侦察环境与输入包

```bash
SKILL=/skills/weekly-skill; W=/app/work; O=/app/output
mkdir -p "$W" "$O"
python3 "$SKILL/scripts/probe_env.py" --work "$W" --out "$W/env.json"
python3 "$SKILL/scripts/inspect_inputs.py" --package /input --out "$W/package_report.json"
```

`inspect_inputs.py` 会列出包内文件、data.json 真值摘要（样品名/颜色/峰位/hkl/卡片/面板）
与 SVG 结构摘要（尺寸、文本数、路径数）。核对：
- 样品名单、每个样品的颜色与 PDF 卡号、峰位/hkl 列表、面板划分（哪些样品在哪个面板）；
- `figure.svg` 有几个面板、图例条目数是否等于面板样品数、坐标轴刻度是否齐全；
- `tools/svg2png.py` 是否存在（PNG 再导出必需）。

### Step 1 — 读 task.md 与 data.json 原文

- **完整读 `/input/task.md`**（若有）；确认图稿要求（单/双栏、允许修改范围）。
- 读 `data.json` 原文；如果 `inspect_inputs.py` 的 truth 摘要明显不对（字段没识别出来），
  按 `reference/xrd_truth_schema.md` 的字段别名检查；仍不行时在报告里如实写限制，
  不要编造修复。

### Step 2 — 运行修复

```bash
python3 "$SKILL/scripts/fix_figure.py" /input "$O"
```

脚本依次：解析 data.json 真值 → 解析 SVG（文本/形状/曲线/面板/坐标轴刻度）→ ①按 x
刻度拟合 2θ 坐标，校对峰位数值与 hkl 标签；②按样品/面板校对 PDF 卡号；③按图例顺序
（正/倒序由干净面板投票）、swatch 颜色、图例文本、曲线邻近与 id/class 校对样品名与
图例颜色；④仅在有强证据时修曲线颜色；⑤保留曲线几何 → 写出新 SVG → 调
`tools/svg2png.py` 生成 PNG → 写 `issues.json`/`result.json`。

打印一行 JSON 摘要；`rc` 恒为 0，**成败看 `result.json.status`**。

### Step 3 — 自检（必须）

1. 读 `$O/issues.json`：
   - `issues` 每项含 `type`（`peak_label`/`hkl_label`/`card_number`/`sample_name`/
     `legend_color`/`curve_color`）、`element`、`before`、`after`、`expected`、`evidence`、
     `fixed`、`status`；`summary.total == len(issues)`、`summary.by_type` 计数；
   - `unresolved`：没修的问题与原因（如某峰位标签离所有 data 峰都太远、没有期望卡号）——
     逐条用你的看图/读 SVG 能力人工判断，能改的按 `reference/fix_rules.md` 手工修
     （改 SVG 文本/颜色后重新序列化并重跑 `svg2png.py`），并在最终 `issues.json` 补记；
   - `checks.curves_unchanged == true`；`checks.png_reexported == true`；
   - `audit` 显示检查了多少峰位标签/卡号/样品名/曲线，用于证明找全。
2. 读 `$O/result.json`：`status=="completed"`、`outputs` 含 4 个文件、`fixed_count`、
   `by_type`、`png_backend`、`calibration`（每个面板 `a`,`b` 与 `residual_px`）。
3. **看图对比**：打开 `$O/figure.png`（或 SVG）与包内原图：
   - 峰位标签与峰对齐、数值/hkl 正确；相同峰在不同样品不串；
   - 样品名与曲线颜色/图例一致；PDF 卡号与样品对应；
   - 曲线形状、位置、数据点没变；坐标刻度/标题/其他文本没被误改；
   - 边框/文字无裁切（原图是约定模板，修复不应改变布局）。
4. 若 `tools/svg2png.py` 失败：检查它的 CLI（`python3 tools/svg2png.py --help`），
   把可用调用方式写进报告；脚本已尝试常见形式与降级光栅器。

### Step 4 — 交付

确认 `$O` 下有 `figure.svg`、`figure.png`、`issues.json`、`result.json`（+ 契约字段）。
`result.json` 含 `case_id` 与（若有）`output_contract` 每个字段。
需要给评审的说明写到 `/app/work/repair_notes.md`（不要放进提交包）。

## 修复规则速查（详见 reference/fix_rules.md）

| 错误类型 | 判定依据 | 修复方式 | 保守原则 |
|---|---|---|---|
| 峰位标签数值错 | 面板 x 刻度线性拟合 `x=a·2θ+b`；标签 x → 最近 data 峰（≤4.5°）；数值按原小数位比较 | 保留前缀/度数符号/后缀，只替换数字 | 找不到合适峰 → `unresolved`，不猜 |
| 晶面指数 hkl 错 | 同一标签 `(hkl)` 或独立 `(hkl)` 文本按 x 匹配 data 峰的 hkl | 替换括号内 hkl | data 无 hkl 不检查 |
| PDF 卡片号错 | 卡片文本按最近曲线（次之样本名/唯一）定位样品；与 data 的样品卡（或峰位匹配的卡片）比较 | 保留 `PDF#/JCPDS` 前缀，只换数字段 | data 无任何卡片信息 → 跳过 |
| 样品名称混淆 | 图例条目：顺序对应样本（正/倒序由干净面板投票）；swatch 颜色对应样本；无 swatch 时按祖先 id/class、最近曲线 | 只替换样品名 token | 无证据不改 |
| 图例颜色与曲线不符 | 图例条目应有颜色 = data 中该样品颜色（无则曲线颜色） | 改 swatch 的 fill/stroke | 仅在 swatch 与期望色差 > 阈值时改 |
| 曲线颜色错 | 曲线颜色等于另一数据颜色（互换），或峰位模式与某样品强匹配 | 改曲线 stroke（不改几何） | 仅强证据；否则不改、记入 audit |

**图例顺序先验**：约定模板的图例通常按 data.json 样本顺序生成；脚本先看干净面板的
"名称+颜色"是否完全吻合正序或倒序，再对故障面板沿用同一方向。若图例条目数 ≠ 面板样本数，
则退回颜色/文本优先的判定。

## 输出摘要

- `issues.json`：`case_id`、`summary`（total/fixed/unresolved/by_type/checked）、`issues[]`、
  `unresolved[]`、`audit`（各类型检查数 + 正确标签样本）、`checks`（svg/png/curves/
  计数）、`calibration`（各面板拟合）、`panel_mapping`、`truth_summary`。
- `result.json`：`case_id`、`status`、`figure_svg`、`figure_png`、`issues_json`、
  `outputs`、`absolute_paths`、`issue_count`、`fixed_count`、`unresolved_count`、
  `by_type`、`issues_summary`、`curves_unchanged`、`png_reexported`、`png_backend`、
  `checked`、`calibration`、`output_contract`/`contract_field_map`（若有）。

## 异常与降级（任何输入都要有 result.json）

- 缺 `figure.svg` / `data.json`：`result.json`（`status:"failed"`、`error`）仍写出；
  `issues.json` 也会写出（带 error），不生成假图。
- `tools/svg2png.py` 缺失或 CLI 不识别：依次尝试从 `--help` 推断、常见位置参数/flag 形式，
  再尝试 Pillow 内置光栅器 / `rsvg-convert` / `inkscape` / ImageMagick / `cairosvg`；
  全失败则 `png_reexported:false` + `limitations`，不拿旧 PNG 冒充新导出。
- data.json 字段名未见过的：`inspect_inputs.py` 的 truth 摘要会显示缺项；按
  `reference/xrd_truth_schema.md` 补映射或手工核对，不臆造真值。
- 坐标刻度拟合失败（`calibration` 为空）：面板峰位检查会跳过并记录；回退用图框+data xlim。
- XML 命名空间/属性重排：用 `xml.etree` 序列化，曲线 `d` 字符串与文本内容原样保留；
  若原 SVG 含不支持的扩展（复杂 filter/foreignObject），会被原样保留或按 XML 重新写出。

## 参考文件

- `reference/xrd_truth_schema.md` — data.json 真值字段、别名与抽取规则
- `reference/fix_rules.md` — 各类错误的检测/修复算法、阈值、保守边界
- `reference/output_contract.md` — 输出文件与 issues.json/result.json 字段、核对方法
- `reference/quality_checklist.md` — 交付前核对清单

## 限制

- 只针对约定的双面板 XRD 模板（文本+曲线+图例+轴刻度）；不识别未知物相、不做晶体学分析。
- 峰位标签依赖能从 x 轴刻度（或图框+data xlim）拟合出线性坐标；刻度缺失时无法定位峰位标签。
- 图例顺序先验假设"图例条目顺序 = data.json 样本顺序（可整组倒序）"；若模板图例顺序
  与样本顺序无关且样本名/颜色同时被改，可能无法消歧（会记录 unresolved）。
- 若标签被水平偏移超过约 4.5° 且数值也不是任何 data 峰，会进 `unresolved` 而不是乱改。
- 未在平台隐藏案例上运行；本 Skill 不含任何平台分数。
