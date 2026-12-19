# SUBMISSION — 科研绘图·XRD 图稿自查与修复（S01）

## 好任务

**面向任务**：给定约定双面板模板的 XRD 图稿包（`figure.svg`、`figure.png`、`data.json`、
`tools/svg2png.py`），以 `data.json` 为真值做**自查与修复**：找出并修正峰位标签标错
（数值 / hkl）、样品名称混淆、PDF 标准卡片编号写错、图例颜色与曲线对不上等问题；
只改错误内容、保留原本正确的实验曲线和版面；再用包内工具从修复后的 SVG 重新导出 PNG。

**典型输入**：`/input` 下的图稿包；样品数量/名称、衍射峰位、坐标刻度、标准卡片数据、
单/双栏版面会随案例变化。  
**期望产出**：`figure.svg`（修复后矢量图）、`figure.png`（由修复后 SVG 重新导出的位图）、
`issues.json`（逐项问题与修复/核对记录）、`result.json`（统一约定）。

**明确不处理**：自动识别未知物相、Rietveld 精修/晶体结构分析、给出新的材料学结论；
修复任意非模板图；修改实验曲线数据或原本正确的数据位置/布局。

**为什么值得做**：XRD 拼图里"峰标签标错、样品名/图例颜色混、PDF 卡号写错"很常见，人工逐项
比对费时且易漏；把"对照 data.json 找错 → 最小修复 → 重新导出并核对矢量/位图一致"固化为
可复用 Skill + 确定性脚本，可以让每一步修改都有数据依据、可审计、可复跑。

## 好作品

**入口与分工**

| 文件 | 职责 |
|---|---|
| `SKILL.md` | 触发条件、不变量、运行时契约、5 步工作流、修复规则速查、异常降级、限制 |
| `scripts/fix_figure.py` | 主脚本：`fix_figure.py <图稿包目录> <输出目录>`；解析真值/SVG → 检测并修复四类错误 → 保留曲线几何 → 写 SVG → 调 `tools/svg2png.py` 导出 PNG → 写 `issues.json`/`result.json` |
| `scripts/xrd_truth.py` | 从 data.json 容错抽取样品（名称/颜色/峰位/hkl/卡片/曲线/面板）、标准卡片、面板与 x 范围/刻度 |
| `scripts/svg_utils.py` | SVG 解析与最小编辑：transform 绝对坐标、文本测量、颜色、形状 bbox、路径点、序列化（只改文本/颜色） |
| `scripts/render_preview.py` | svg2png 工具不可用时的 Pillow 近似光栅器（降级） |
| `scripts/inspect_inputs.py` / `scripts/probe_env.py` | 只读包检查 + 真值/SVG 摘要；环境侦察 |
| `scripts/selfcheck.py` | 自造双面板图稿包、注入错误、跑修复并断言（28 项检查） |
| `reference/*.md` | data.json 字段、检测/修复算法与阈值、输出结构、核对清单 |
| `examples/synthetic_case/` | 合成示例包（非隐藏案例；不含 PNG 二进制） |

**主要步骤与判断规则**

1. **svg2png 再导出**：尝试从 `--help` 推断 CLI、常见位置参数/flag 组合，再降级到
   Pillow 光栅器 / rsvg-convert / inkscape / ImageMagick / cairosvg；`png_backend` 如实记录。
2. **面板与坐标轴**：优先用 id/class 含 panel/subplot/chart 的组切分，其次两个大图框、
   曲线最大间隙、x 中线；用 x 刻度文本拟合 `x=a·2θ+b`（按 y 行聚类、要求在曲线/图框底部
   之下、单调、覆盖 data 峰位范围、残差 ≤ max(6px,2% 图宽)），回退"图框 + data xlim"。
3. **峰位标签**：按 x 位置映射到最近 data 峰（≤4.5°；数值可作偏移兜底），按原小数位比较
   并只替换数字；保留 `2θ=`/`°`/后缀/空白。hkl（标签内或独立 `(hkl)`）按同一峰比对替换。
4. **PDF 卡号**：卡片文本按"最近曲线→样品→data 卡（或峰位最匹配的卡片）"定位，次之最近
   样本名、唯一期望卡；保留 `PDF#/JCPDS` 前缀只换数字段，能识别"有效卡号互换"这类错误。
5. **样品名与图例颜色**：图例条目 = 带 swatch 的文本；若条目数 = 面板样本数，用
   "图例顺序对应 data 样本顺序（整组正/倒序）"，正/倒序由干净面板投票决定（满分为
   "颜色+名称全吻合"），故障面板沿用同一方向；无 swatch 时按祖先 id/class、最近曲线、
   单样本面板、文本本身确定期望。名称按 token 替换（保留括号说明/空白）；swatch 颜色设为
   期望样品的 data 颜色（无则曲线颜色）；仅当曲线颜色与另一数据颜色互换或峰位模式强匹配
   时才改曲线颜色。
6. **保护原图**：只改文本内容与颜色属性；所有 `<path d>` 与点坐标不变（`curves_unchanged`
   校验）；无证据不改，进 `unresolved`。
7. **如实报告**：`issues.json` 记录 `type/element/before/after/expected/evidence/fixed/status`、
   `audit` 检查计数、`calibration`、`panel_mapping`、`unresolved`；`result.json` 汇总并
   填 `output_contract` 字段。

## 好效果

以下均为本地实际运行（**合成**双面板图稿包，非隐藏/正式案例；Python 3.14 + 标准库，
Pillow 仅作预览/降级光栅器）。命令：

```bash
XRD_SKILL_SCRIPTS=outputs/scripts python3 outputs/scripts/selfcheck.py --work work --out work/selfcheck_report.json
# → all_ok: true；28 项断言全部通过
```

| 合成案例 | 覆盖点 | 实测结果 |
|---|---|---|
| ① 注入错误（2 面板 × 2 样品；3 样品 A/B/C，5 类错误） | 图例名称错/图例颜色错（3 处）、峰位数值错（2 处）、hkl 错（2 处）、PDF 卡号错 + 有效卡号互换（3 处） | `status:completed`；**11 项修复**：`peak_label 2 + hkl_label 2 + card_number 3 + sample_name 1 + legend_color 3`；修复后 SVG 文本含 `25.3° (101)`、`36.1° (101)`、`33.9° (101)`、`PDF#78-1234`、`PDF#80-2222`、`PDF#71-5555`；两面板图例恢复为 `[(Sample A,#1f77b4),(Sample B,#d62728)]` / `[(Sample B,#d62728),(Sample C,#2ca02c)]`；**4 条曲线 `d` 完全一致**；PNG 由 `tools/svg2png.py` 重新导出（29,902 bytes）；`unresolved:0`；`audit` 检查 12 个峰位标签、4 个卡号、4 条曲线 |
| ② 干净模板 | 不应误报/误改 | **0 issues、0 unresolved**；文本列表与曲线 `d` 与原图一致；`audit` 检查 12 个峰位标签、4 个卡号、4 条曲线均判正确；`legend_swatches_checked:0`（没有需要改的 swatch） |
| ③ 另一错误组合 | 仅图例颜色错 + 面板 b 两张有效卡号互换 + 峰位数值错 | `status:completed`；**4 项修复**：`legend_color 1 + peak_label 1 + card_number 2`；峰位 `20.0° (110)`→`27.4° (110)`；两张卡号互换被纠正；swatch 恢复 `[#1f77b4,#d62728]` |
| ④ 失败路径（缺 data.json） | 任何输入都要有 result.json | `status:"failed"` + `FileNotFoundError: data.json not found under ...`；`result.json`、`issues.json` 仍写出 |

**额外变体测试（同一套脚本，实际执行）**：倒序图例干净模板 → 0 issues（全局方向投票识别倒序）；
倒序图例 + 一个名称错 → 正确改成 `Sample B`；去掉 panel 分组（仅靠图框/曲线/刻度）→ 0 issues、
两个面板轴拟合斜率均为 6.0 px/°、残差 0；曲线旁基线样品名写错（`Sample B` 写在 A 的曲线上）→
按最近曲线纠正为 `Sample A`；data.json 不含颜色字段、图例名称互换 → 用曲线颜色纠正两处名称；
`svg2png.py` 采用 `--svg/--png` flag 形式 → 通过 `--help` 推断 CLI 成功生成 PNG；
data.json 变体（`samples` 为名称→dict 的 map、`pdf_cards` map、`panel` 字段）→ 正确抽出
A/B 样品、颜色、卡片与两面板。

**目视验证**：打开过合成案例 ① 修复后的 `figure.png` 与 SVG 文本：两面板、峰位标签与峰对齐、
卡号与曲线对应、图例名称/颜色一致；曲线形状与位置未变。

**已知限制（如实）**：峰位修复假设"标签内容错在正确位置/小偏移"，不会移动大幅偏移的标注
（进 `unresolved`）；图例顺序先验假设模板图例按 data 样本顺序（可整组倒序），若模板图例顺序
与样本顺序无关且名称/颜色同时被改可能无法消歧；data.json 字段名完全在别名表外时需按
`reference/xrd_truth_schema.md` 补映射；`figure.png` 质量取决于包内 `tools/svg2png.py`
（本 Skill 只保证"由修复后 SVG 重新生成"并记录 backend；降级光栅器是 Pillow 近似渲染）；
曲线颜色仅在强证据下修改；未在平台隐藏案例上运行，本提交不含平台分数。
