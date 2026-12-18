# 风格归一规则（哪些改、哪些不改）

目标：系列图之间**同类对象画法、图标、配色、字体、字号、线宽统一**，同时**原有科学内容与
版面结构不丢**。本 Skill 的选择是：只改表现属性（presentation attributes）+ 按映射替换占位，
不重排、不重绘、不改标签（`terms.csv` 的规范替换除外）。

## 1. 会改的属性

| 属性 | 规则 | 记录 |
|---|---|---|
| `fill` / `stroke` / `stop-color` / `flood-color` / `color` / `background-color` | `color_direct_map` → 调色板精确匹配 → 加权 RGB 最近调色板色；`none`/`url(#…)` 不动 | `change_log.per_figure.<fig>.color_map` |
| `style` 属性与 `<style>` CSS 规则里的颜色 | 同上（CSS 规则整体重写） | 同上 |
| `font-family`（元素属性、`style`、CSS） | 统一为 `style_config.fonts.families[0]`；所有 `<text>`/`<tspan>` 显式带上规范字体 | `font_map` |
| `font-size`（仅当 `style.json` 给了字号刻度） | 取整到最近刻度 | `font_size_map` |
| `stroke-width`（有 stroke 的元素） | 取整到最近规范线宽；缺省 1 也参与 | `stroke_width_map` |
| 背景矩形 | 仅 `background` 给定且识别为背景（id/class 含 bg/background 或覆盖画布） | `background_forced` |
| 文字内容 | 只做 `terms.csv` 的 variant→canonical | `term_replacements` |
| 占位元素 | `<g>`/`<rect>`/`<shape>`/`<use>` 替换为素材；`<text>` 保留标签并在上方插图标；`count` 并排复制 | `assets[]` |

## 2. 不改的内容

- 元素位置、尺寸、`transform`、`viewBox`、分组结构、`id`/`class`/`data-*`（除新增的 `data-asset`/
  `data-object` 包装组）、`rx/ry`、路径 `d`、`clipPath`、滤镜、渐变结构、`stroke-dasharray`、
  `text-anchor`、`font-weight`、`opacity`、`<title>`/`<desc>`。
- 画布方向与尺寸（例外：素材无占位时底部图标条扩展画布，记录 `extended_canvas_for_asset_strip`
  并触发 `W_CANVAS_CHANGED`）。
- 科学术语/数字除 `terms.csv` 替换外不动。
- 不生成新节点、不删节点（占位替换除外，且替换动作逐条记录在 `changes.assets`）。

## 3. 颜色映射的细节

- 调色板来源：`style.json` 中所有颜色样字符串（role = JSON 路径末级 key）；若没有，退化为第一张
  图的颜色序（`palette_source: first_figure`）。
- 直接映射：`style.json` 中 `{旧色: 新色}`（key 与 value 都是颜色）或 `"旧色->新色"` 先查。
- 中性色保留：`max-min` 饱和度 < 0.14 或亮度 < 0.14 或 > 0.9 的颜色，若距最近调色板色 > 90，
  **保留原色**（常见于黑色正文、灰色图注、白底），避免把文字/背景染成主题色。
- 映射结果写入 `color_map: {"#old": {"to": "#new", "count": n}}` 与 `color_kept_neutral`。
- 可手改 `style_config.json` 的 `palette`/`color_direct_map` 后重跑 Step 4（apply 是幂等的）。

## 4. 字体/字号/线宽

- 字体族取 `style_config.fonts.families[0]`；`style.json` 若给多个候选（如 `"Arial, sans-serif"`）
  第一项为规范字体。`unresolved` 记录缺字体。
- 字号：只有 `style.json` 明确给了刻度（如 `size_scale: {title: 20, label: 14, caption: 11}`）才
  `size_snap=true`；否则保留原字号（避免擅自改层级）。
- 线宽：优先 `style.json` 的 stroke/line width（单一标量 → 写为列表 `[1.6]`，全部取整到 1.6）；
  没有则取全系列众数（`stroke_source: observed_mode`）。`none`/无 stroke 的元素不动。
- `stroke-dasharray`（虚线语义）不改。

## 5. 可读性/科学正确性检查（finalize 强制）

- 输出颜色 ∈ 调色板 ∪ 保留中性色；字体 = 规范字体；字号/线宽 ∈ 规范刻度（若启用）。
- 原有文字标签全部保留（terms 替换的等价形式算保留）；术语变体不残留。
- 画布方向不变；素材按对象/目标图/数量出现；PNG 预览非空白。
- 原图标签数量 before/after 记录在 `figure_manifest.json`；新增标签（素材自带/图标条）只告警
  `W_LABEL_ADDED`，需在 `change_log` 说明。

## 6. 为什么这样做（评审视角）

- **风格统一**：所有图共用同一 palette/font/size/stroke 刻度，可由 `style_config.json` 一键复用
  （`upsert_figure.py` 对新图执行同一检查）。
- **内容保留**：标签、位置、方向、拓扑不变 ⇒ 原有科学内容不被篡改。
- **素材用对**：`assets_map` 的对象/素材/数量/目标图被 `asset_mapping.json` 与 `E_ASSET_NOT_USED`
  逐条核对。
- **可复用**：`style_config.json` + `asset_mapping.json` + `upsert_figure.py` 让新增/替换图稿
  沿用已确认规则；`placeholder_convention_suggestion` 给出推荐占位写法。
