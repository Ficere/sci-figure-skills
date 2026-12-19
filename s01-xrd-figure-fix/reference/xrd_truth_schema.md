# data.json 真值抽取规则（容错）

题面没有固定 data.json 的字段名；`scripts/xrd_truth.py` 用"结构识别 + 字段别名"抽取。
先跑：

```bash
python3 /skills/weekly-skill/scripts/inspect_inputs.py --package /input
```

查看输出里的 `truth`（samples/cards/panels）是否与你读到的 data.json 原文一致。
若不完整，按下面的字段名/结构检查你的 JSON；必要时可手工核对后调整（见文末）。

## 1. 样品（samples）

识别来源（按优先级合并、按 名称+峰位+卡片 去重）：

1. 键 `samples` / `patterns` / `traces` / `curves` / `series` / `spectra` / `xrd_patterns`
   下的 dict 列表，或按名称索引的 dict；
2. 任何看起来像样品的 dict（有名称类字段 + 峰位/卡片/曲线/颜色类字段）；
3. 根级平行表：`sample_names`/`names`/`sample_order`/`sample_list`（字符串数组）+
   `peaks`/`colors`/`pdf_cards`/`curves` 等以名称为键的映射。

字段别名：

| 语义 | 识别的键（归一化后） |
|---|---|
| 名称 | `name`, `sample_name`, `sample`, `label`, `id`, `title`, `legend`, `display_name`, `phase`, `material`, `formula`, `compound`, `sample_label`, `sample_title`, `legend_label`, `display` |
| 颜色 | `color`, `colour`, `stroke`, `line_color`, `curve_color`, `hex`, `color_hex`, `line_colour`, `marker`, `fill`（值需像 `#rgb/#rrggbb/rgb()`） |
| 峰位 | `peaks`, `peak_positions`, `peak_list`, `peak_data`, `peaks_2theta`, `peak_2theta`, `two_theta`, `positions`, `reflections`, `diffraction_peaks`, `hkls`, `peak_table`, `marked_peaks`, `annotations`；或样本级 `peak_positions`/`positions`/`two_theta` 数组 + `hkls` 数组 |
| 峰位元素 | 数字、`"25.3"`、`[x, y]`、`{pos|position|two_theta|2theta|angle|x|value|peak: …}`；可带 `hkl|indices|miller`、`intensity|counts|height|rel`、`pdf|card`、`label|text` |
| PDF 卡 | `pdf`, `pdf_card`, `card`, `card_no`, `card_number`, `jcpds`, `standard_card`, `standard`, `pdf_number`, `reference_card`, `ref_card`, `icdd`, `icsd`, `card_code`（字符串或 `{code|pdf|card|jcpds|id|name|label|value}`） |
| 面板 | `panel`, `panel_id`, `panel_index`, `panel_name`, `subplot`, `axes`, `axis`, `group`, `column`, `col`, `position` |
| 曲线 | `curve`, `data`, `trace`, `pattern`, `profile`, `spectrum`, `xy`, `points`, `values`, `intensity`；或样本级 `x`/`y` 数组；`{x:[…], y:[…]}` 或 `[[x,y],…]` |
| 面板范围 | `xlim`, `x_range`, `x_limits`, `domain`, `2theta_range`, `range`（`[min,max]`） |
| 刻度 | `xticks`, `x_ticks`, `tick_values`, `tick_labels`, `xtick_values`（数值数组） |

峰位还可以是：
- dict 映射 `hkl -> pos`（如 `{"101": 25.3, "004": 37.8}`）；
- dict 的数组字段（`two_theta`/`positions` + `intensity` + `hkls` 按索引配对）。

## 2. 标准卡片（cards）

- 键 `cards` / `pdf_cards` / `references` / `standards` / `jcpds` / `standard_cards` /
  `reference_cards` / `card_list`：
  - list：每项 `{pdf|card|code|jcpds|id|name, peaks|positions|two_theta|hkl|...}`；
  - dict：`code -> {peaks...}` 或 `code -> [positions]` 或 `code -> "..."`。
- 样本自身的 `card`/`pdf` 字段也会补成一张卡片条目（可能没有峰位）。
- 卡片代码标准化比较：去掉前缀/空格/连字符后取数字（`PDF#78-1234` 与 `78-1234` 同）。

## 3. 面板（panels）

- 键 `panels` / `subplots` / `axes` / `charts` / `figures` / `xrd_panels` 下的 list：
  - `id`/`panel`/`label`/`name`/`key` → 面板标识；
  - `title`/`panel_title`/`heading`/`caption` → 面板标题；
  - `samples` / `patterns` / `traces` / `curves` / `series` / `items` / `data` / `xrd` /
    `datasets` / `entries` → 样品引用（字符串名或 dict；dict 会与全局同名样本合并）；
  - `xlim`/`x_range`/`x_limits`/`domain`/`range`、`xticks`/`x_ticks`/`tick_values` 可覆盖根级值。
- 没有 `panels` 时：按样品的 `panel` 字段分组（≥2 组 → 多面板）；否则一个面板包含全部样品。
- 每个面板的样本附带该面板的 `xlim`/`xticks`，用于坐标轴拟合回退。

## 4. 特殊结构

- 外层包装：`data` / `content` / `task` / `input` / `materials` 内含上述键时会自动解包。
- 名称前后缀（如 `Sample A (anatase)`）：仅当名称作为子串恰好匹配一个样品时才算匹配；
  样品名归一化会做 NFKC、小写、去标点、Unicode 上下标转数字。

## 5. 抽取不完整时怎么办

1. 对比 `inspect_inputs.py` 的 `truth` 与 data.json 原文：缺样品/缺峰位/缺颜色/缺卡片/缺面板？
2. 若字段名不在别名表：在 `xrd_truth.py` 的对应别名表（`NAME_KEYS`/`COLOR_KEYS`/…）补一个，
   或用同义键在 `/app/work` 下复制一份规范化 data.json 后用 `fix_figure.py` 的解析函数手工核对
   （不要修改原始包内容；最终修复仍以原始 data.json 为准，报告中说明映射）。
3. 若 data.json 本身没有某类真值（例如完全没有颜色字段）：对应检查会跳过/回退到
   "曲线颜色/图例顺序"证据；不要凭空指定颜色。
4. 任何无法由 data.json 判定的问题都放进 `issues.json.unresolved`，不伪造修复。
