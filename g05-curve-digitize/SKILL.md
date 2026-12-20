---
name: curve-image-digitizer
description: 从科研曲线图片（PNG/JPG 的二维折线图或竖棒图）与配套 meta.json 中恢复可辨认的数据并重绘为可编辑 SVG：自动识别坐标框与刻度、完成线性/对数/坐标框高度比例纵轴的像素到数值标定、按颜色分离系列、提取曲线点或竖棒高度，输出 data.csv（series,x,y）、真正可编辑的 figure.svg（text 文字 + 矢量数据对象）与 result.json；适用于“曲线图片数据恢复”“把图里曲线变成数据表”“可编辑重绘图表 SVG”“digitize a curve/plot image”“recover data from a chart PNG/JPG”“redraw chart as editable SVG”等场景。
---

# 曲线图片 → 数据表 + 可编辑 SVG（curve-image-digitizer）

把“只剩一张曲线图”的图恢复成**能辨认的数据**与**能改坐标轴/配色/字体的矢量图**。
做法：**读 meta 确认刻度与系列 → 自动识别坐标框与刻度线并标定 → 按颜色分离系列 →
逐列/逐棒提取数值 → 用恢复出的数值重绘 SVG（文字是 `<text>`，数据对象是 `<path>/<rect>/<circle>`）→
用诊断叠加图复核并修正 → 交付真实产物**。

## 何时使用

- 输入是 **PNG/JPG 的二维折线图或竖棒图**（可带图例、网格线、误差棒、散点、分类 x 轴、堆叠柱），
  同时给了 `meta.json`：坐标刻度、轴类型（linear / log / height_fraction）、轴名称，
  以及系列名称、颜色、图表类型。
- 要求产出：`data.csv`（表头固定 `series,x,y`）、`figure.svg`（文字与数据对象真正可编辑）、
  平台约定的 `result.json`。
- 触发示例：「把这张曲线图里的数据恢复出来」「这两个系列分不清，帮我导出 CSV 并重绘成 SVG」
  「y 轴是对数坐标，注意标定」「这是竖棒图，把每根柱子的值读出来」「坐标轴用高度比例表示」。
- **不适用**：自然照片/概念插画/复杂工程图的矢量化；需要找回“原始测量记录”（本题只做估读）；
  3D 图、热图、饼图、多子图拼版；把原 PNG/JPG 直接嵌进 SVG 冒充矢量（严禁）。

## 不变量（任何一步都不能破）

1. **数据来自像素估读**：`data.csv` 是图像估读值，不是原始测量；`result.json`/报告如实写
   `status`（completed / partial / degraded）与 `limitations`，不编造、不虚报。
2. **`data.csv` 表头固定为 `series,x,y`**；系列名逐字用 meta 里的名称；每行一个点（竖棒图为柱顶值）。
3. **坐标轴与系列以 meta 为准**：轴名称、刻度、轴类型、系列颜色、图表类型按 meta；图像用于定位
   像素与校验。meta 字段名不认识时读 `reference/meta_schema.md` 的映射规则或写 overrides。
4. **SVG 必须真编辑**：所有文字是 `<text>`（可改字、字体、字号），曲线/竖棒是 `<path>/<rect>/<circle>`
   （可改色、线宽、位置）；**禁止** `<image>`、base64、把文字转成路径。
5. **图与数据一致**：`figure.svg` 的曲线/竖棒坐标由 `data.csv` 的数值经同一套标定反算得到
   （不是把原图贴上去，也不是另一套数据）。
6. **任何输入都要有 `result.json`**：图像解码失败/缺 meta/空数据时也要产出
   `result.json`（`status=degraded`）、只有表头的 `data.csv` 和仅含坐标轴/图例的 `figure.svg`。
7. **只用 Python 标准库**（Pillow 可选加速 JPEG 解码）；不依赖 matplotlib；不联网。

## 运行契约

- 调用：`python3 /skills/weekly-skill/digitize.py <图片> <meta.json> <输出目录>`
  （脚本内用相对 `__file__` 的 `scripts/` 找库，不依赖当前目录；也接受 `--image/--meta/--out`、
  `--work`、`--overrides`、`--input`）。
- 输入：`/input` 下通常有 `<image>.png|jpg`、`meta.json`（或 `*meta*.json`）、`case.json`
  （可含 `case_id` 与 `output_contract`）。`read_case.py` 自动发现并在缺失时回退。
- 输出（`/app/output`）：`data.csv`、`figure.svg`、`digitize_report.json`、`result.json`。
  `result.json` 含 `case_id` 与 `output_contract` 每个字段（值映射到实际产物文件名）。
- 工作目录 `/app/work`：放 overrides 与诊断（`diagnostic_overlay.png`、`diagnostics.json`、
  `case_brief.json`、`verify_outputs.json`）。**不要把诊断 PNG 放进 `/app/output`**。
- 预算参考：64 次模型请求、900 秒；`digitize.py` 在 1 MP 图上通常 1–6 秒（纯 Python）。

## 工作流（按顺序，不要跳步）

```bash
SKILL=/skills/weekly-skill; W=/app/work; O=/app/output; IN=/input
mkdir -p "$W" "$O"
```

### Step 0 — 环境探测

```bash
python3 "$SKILL/scripts/probe_env.py" --work "$W"
```

看 `modules.PIL`（有则 JPEG 更快）、`external_tools`、`image_routes`。没有 Pillow 也没关系：
内置 PNG 解码（8/16 位、RGB/RGBA/灰度/调色板，透明背景按白底合成）和基线 JPEG 解码器仍可用。

### Step 1 — 读题与输入

```bash
python3 "$SKILL/scripts/read_case.py" --input "$IN" --work "$W"
```

通读 `/input/task.md`（若有）与 `$W/case_brief.json`：
- `image` / `meta` / `case_json` 是哪些文件；`image_info` 的宽高；`output_contract` 有哪些字段。
- 两个轴的 `label / scale / ticks / tick_pixels / range / categories` 是否齐全。
- `series` 的 `name / type / color`；`chart_type`、`stacked`、`categories`。
- 若 series 为空或轴信息缺失 → 先看 `meta.json` 实际键名，按 `reference/meta_schema.md`
  在 `$W/digitize_overrides.json` 里补（不要改输入文件）。

### Step 2 — 先诊断图像，再跑数字化

```bash
python3 "$SKILL/scripts/inspect_image.py" --image "$IN/<image>" --meta "$IN/meta.json" \
    --out "$W/image_report.json" --overlay "$W/inspect_overlay.png"
python3 "$SKILL/digitize.py" "$IN/<image>" "$IN/meta.json" "$O" --work "$W"
```

若文件名不定，用 `read_case.py` 输出里的名字；或直接
`python3 "$SKILL/digitize.py" --input "$IN" --out "$O" --work "$W"`（自动发现）。
看终端摘要：每个系列的 `points`、两个轴的 `calibration method`、`warning`、`figure.svg` 统计。

### Step 3 — 复核诊断（关键！）

打开 `$W/diagnostic_overlay.png`（或 `$W/inspect_overlay.png`）：
- **绿色框** = 识别到的坐标框；应正好压在坐标轴/边框上（只画左+下轴的图也要贴合）。
- **品红短线** = 识别到的刻度线；应与原图刻度一一对应（向内/向外的刻度都支持）。
- **橙色框** = 被排除的图例色块；**红框** = overrides 里排除的区域。
- **黑色小十字** = 恢复出的曲线采样点；应落在原图曲线上（竖棒图在轴下方打点）。
同时看 `$O/digitize_report.json`：`calibration.x/y.method` 与 `residual`、`ticks_detected`、
`palette_peaks`、`series[].stats`、`warnings`。

判断与处理：
- `method` 为 `meta_tick_pairs` / `detected_ticks` / `meta_range`：可信；`residual` 为变换空间
  最大残差（线性=数值单位，对数=log10 单位）。
- `method` 为 `ticks_span_frame`：只有刻度值、没有像素/范围，按“首末刻度贴坐标框”假设，
  可能有轴留白偏差 → 尽量在 overrides 里给 `range` 或 `tick_pixels`。
- `method` 为 `normalized_frame`：没有可用刻度信息，数值是 0–1 框内归一化坐标 → 必须从
  meta/task.md 或看图补 `range` / `ticks+pixel`。
- 某系列 `points=0`：颜色没匹配上（meta 颜色与图差异大）或图例框误吞；看 `warnings`，
  在 overrides 里给 `series[].color`（图像里真实颜色，可取 `palette_peaks`）或 `legend_bbox`。
- 曲线有点明显偏离原图：刻度误匹配 → 给 `x.tick_values + x.tick_pixels` 或 `range`。
- 坐标框没对准：给 `plot_bbox: [x0,y0,x1,y1]`（原图像素坐标）。

### Step 4 — 用 overrides 修正并重跑（迭代到满意）

把修正写到 `$W/digitize_overrides.json`（每次重跑 Step 2 的 digitize 命令即自动读取；
也可 `--overrides FILE`）。字段见下表与 `reference/troubleshooting.md`：

```json
{
  "plot_bbox": [x0, y0, x1, y1],
  "x": {"scale": "linear", "range": [0, 10], "ticks": [0, 2, 4, 6, 8, 10],
        "tick_pixels": [119.5, 265.5, 411.5, 557.5, 703.5, 849.0],
        "label": "time (s)", "categories": ["A", "B", "C"]},
  "y": {"scale": "log", "range": [1, 1000], "ticks": [1, 10, 100, 1000],
        "tick_pixels": [559.5, 396.0, 233.0, 70.0], "invert": false},
  "series": [{"name": "A", "color": "#1f77b4", "type": "line"}],
  "legend_bbox": [x0, y0, x1, y1],
  "exclude_boxes": [[x0, y0, x1, y1]],
  "stacked": false,
  "max_points": 800,
  "alpha_min": 0.35, "perp_tol": 40.0
}
```

- `tick_pixels` 与该轴 `ticks` 一一对应（x 轴像素从左到右；y 轴像素从下到上对应数值从小到大，
  上面示例的 `y.tick_pixels` 已按“数值升序”书写：`[1→bottom, 10, 100, 1000→top]`；
  写成升序/降序都可，程序按像素排序后与升序数值配对）。
- 图例框自动识别不可靠时给 `legend_bbox`；图内批注/水印干扰时给 `exclude_boxes`。
- 竖棒图：分类 x 轴给 `x.scale="category"` + `x.categories`（必要时 `x.tick_pixels` 给每个
  类别的像素位置）；堆叠柱给 `"stacked": true`（或 meta 里 `stacked`/`bar_mode: "stack"`）。

### Step 5 — 交付门禁

```bash
python3 "$SKILL/scripts/verify_outputs.py" --outdir "$O" --meta "$IN/meta.json" \
    --case "$IN/case.json" --work "$W"
```

必须 `RESULT: PASS`：`data.csv` 表头/数值/系列齐全；`figure.svg` 合法 XML、含 `<text>` 轴名/
刻度/图例、含数据矢量对象、无 `<image>`/base64；`result.json` 有 `case_id` 与契约字段且文件存在；
`output` 目录只有 `.csv/.svg/.json`。若 FAIL，按输出的 FAIL 行修正（多数是缺系列/缺标签/
contract 字段映射）后重跑 digitize + verify。

### Step 6 — 最终核对（30 秒）

- 打开 `$O/figure.svg`（或它的截图）核对：坐标轴范围/刻度/轴名称、曲线颜色、图例是否与原图对应；
  文字是文本、曲线可选中编辑。
- `$O/data.csv` 的前几行与数据范围是否合理（x、y 量级与轴刻度一致）。
- `$O/result.json`：`status`、`data_csv`、`figure_svg` 与契约字段；`digitize_report.json`
  的 `warnings`/`limitations` 是真实存在的情况，没有虚报。
- `$O` 中没有诊断 PNG、没有二进制。

## 标定规则（引擎内置，详见 reference/calibration.md）

1. **meta 给了刻度值 + 刻度像素**（`ticks` 与 `tick_pixels` 成对）：直接最小二乘拟合
   （对数轴拟合 `log10(value) ~ pixel`）→ `method=meta_tick_pairs`。
2. **识别到刻度线 + meta 给了刻度值**：把刻度线像素与数值升序配对拟合；容忍小刻度、
   多检出的杂散刻度（如曲线穿过坐标轴）与缺失刻度（最多丢 2 个，按残差 < 2 px 筛选，
   再用“预测刻度落回检出刻度”的一致性 + meta range 一致性 + 匹配数量排序）→ `detected_ticks`。
3. **meta 给了轴范围**：`range` 映射到坐标框（x: 左→右；y: 下→上；log 取 log10）→ `meta_range`。
4. **`height_fraction`**（按坐标框高度比例）：默认纵轴 0 在框底、1 在框顶；`invert: true` 可翻转；
   若 meta 同时给了刻度则按 2/3 处理。
5. 只有刻度值没有像素/范围 → `ticks_span_frame`（提示可能有轴留白误差）；
   什么都没有 → `normalized_frame`（0–1），并在 `warnings` 里明说。
- x 轴若为分类轴（`scale: "category"`，meta 的 ticks 是字符串或给了 `categories`）：
  不拟合数值，按类别像素位置（`tick_pixels` → 检出的刻度线 → 均匀分布）把柱中心/点映射到类别名，
  `data.csv` 的 `x` 写类别名。
- 对数轴：`data.csv` 写真实数值（不是 log）；`figure.svg` 的刻度标签默认写成 `10⁰ 10¹ 10² 10³`
  （meta 显式给 `tick_labels` 时用 meta 的写法）。

## 提取规则（引擎内置）

- **颜色匹配**：按“背景色 + 系列色”的线性混合模型匹配（`alpha ≥ alpha_min`、垂直距离 ≤ `perp_tol`），
  能吸收抗锯齿边缘与 JPEG 色偏；网格线（浅灰长直线）自动识别并排除；系列色会先向图中实际主色
  微调（`palette_peaks`），但 SVG 仍优先使用 meta 的显式十六进制颜色。
- **图例**：自动识别图例色块组（多系列同 x 区间、纵向排列的短色条；或散点图的孤立标记 + 右侧文字；
  或角落处色条 + 右侧深色文字）并整框排除，避免图例被当成数据点；识别不准时用 `legend_bbox`。
- **折线**：每列像素按最近颜色取 y（同列多簇取最大簇中位数）；连接的团块保留，孤立的紧凑小块
  （批注文字、离群标记）在存在主线时丢弃；最多保留 `max_points`（默认 800）个点（等距抽稀）。
- **散点**：每个独立团块的中心为一个点。
- **竖棒**：每个连通团块为一根柱；柱顶取“宽度 ≥ 柱体宽度 60% 的最上一行”，
  避免误差棒须线/帽把数值抬高；按柱中心聚合分组（分组柱），类别轴映射到类别名；
  若柱体 x 区间重叠或 meta 标 `stacked` → 堆叠模式，数值为每段高度，SVG 按系列顺序堆叠绘制。
- **柱宽/中心**：用柱体最大行宽与柱中心；柱高从 y=0 基线算（若 0 不在轴范围内则从框底算）。

## 输出契约（/app/output）

| 文件 | 内容 |
|---|---|
| `data.csv` | 表头固定 `series,x,y`；折线/散点每行一个采样点；竖棒每行一根柱（`x` 为数值或类别名，`y` 为柱顶值/堆叠段值）。数值 6 位有效数字，按系列名与 x 排序。 |
| `figure.svg` | 可编辑 SVG：`viewBox` + 白底；`<g id="axes">` 含坐标框、`<text>` 刻度标签、`<text>` 轴名；`<g id="series">` 含每个系列的 `<path class="series-line" data-series="名称">` 或 `<rect class="data-bar" data-series="名称">` 或 `<circle>`；`<g id="legend">` 含色标与 `<text>` 系列名；`<metadata>` 记来源与标定方法。无 `<image>`/base64。 |
| `result.json` | `case_id`、`status`（completed/partial/degraded）、`skill`、`outputs`、`data_csv`、`figure_svg`、`files`、`absolute_paths`、`summary`、`limitations`，以及 `output_contract` 每个字段（值=对应文件名）。 |
| `digitize_report.json` | 来源图像（尺寸/解码路径）、坐标框与来源、背景色、两轴标定（方法/系数/残差/刻度对）、检出刻度、调色板主色、各系列点数与颜色（显示色/匹配色）、图例框、排除框、SVG 统计（text/vector/raster_embedded）、`warnings`、`limitations`、耗时。 |

## 异常处理与降级

| 情况 | 行为 |
|---|---|
| 缺 meta / meta 字段名陌生 | 解析器容错（见 reference/meta_schema.md）；无 series 时仍输出空 `data.csv` + 仅坐标轴图 + `result.json`（partial/degraded），warnings 说明 |
| meta 无 series | `status=partial`，`figure.svg` 只有坐标轴/无图例，报告写明 |
| 图像解码失败（非 PNG/JPG、损坏、拦截） | `status=degraded`：`data.csv` 仅表头；`figure.svg` 用 meta 的范围/刻度画坐标轴与图例（注明“未提取数据”）；`result.json` 有 `errors` |
| 图像尺寸 > 3 MP | 自动按工作分辨率降采样（并缩放 meta 像素坐标），报告说明 |
| 无 Pillow + JPEG | 用内置基线 JPEG 解码器；仍失败则外部转换器（sips/magick/convert/ffmpeg/djpeg）；最后降级 |
| 透明背景 PNG | 按白底合成 |
| 轴没有刻度线 | 用 meta 的 `range`；没有 range 时用刻度值贴框（告警） |
| 非白背景 | `estimate_bg` 取框内众数色；半透明/抗锯齿按混合模型匹配 |
| 运行异常（未预期） | `digitize.py` 兜底仍写 `result.json`（`status=error`）+ 空 `data.csv` + 占位 SVG，并打印 traceback |
| 只有 PNG 但带调色板/16 位/灰度/RGBA | 内置解码器全覆盖（非隔行）；Adam7 隔行转 Pillow/外部转换器 |

## 文件分工

| 文件 | 作用 |
|---|---|
| `digitize.py` | 入口：`digitize.py <image> <meta> <out>`；异常兜底写 `result.json` |
| `scripts/digitlib.py` | 主流程：坐标框检测、刻度检测、标定、颜色匹配、连通域、折线/散点/竖棒提取、诊断叠加图、输出与 `result.json` |
| `scripts/metaspec.py` | 容错解析 `meta.json`/`case.json`（轴、刻度、范围、系列、类别、图例、契约）与 overrides 合并 |
| `scripts/svgplot.py` | 可编辑 SVG 渲染（轴/刻度/轴名/图例/曲线/柱/散点；无位图） |
| `scripts/imgio.py` | 纯标准库 PNG 解码/编码（RGB/RGBA/灰度/灰度+α/调色板/16 位/1-2-4 位；透明按白底合成）、颜色解析/混合工具、JPEG 级联加载 |
| `scripts/jpeg_lite.py` | 纯 Python 基线 JPEG 解码器（SOF0/SOF1、4:4:4/4:2:2/4:2:0、重启标记） |
| `scripts/synthchart.py` | 自检用的合成图绘制（抗锯齿线、柱、刻度、文字、图例、透明 RGBA 输出），仅自检用 |
| `scripts/probe_env.py` | 环境探测（Pillow/numpy/外部转换器/解码路径） |
| `scripts/read_case.py` | 扫描 `/input`，生成 `case_brief.json`（文件哈希、图像信息、解析后的轴/系列/契约） |
| `scripts/inspect_image.py` | 单图诊断：坐标框、刻度、背景、网格线、主色、标定预览；可出叠加图 |
| `scripts/verify_outputs.py` | 交付门禁：CSV/SVG/result/报告/扩展名/契约映射 |
| `scripts/selfcheck.py` | 156 项断言的合成端到端自检（A–M 13 个案例 + 负例），见 `reference/quality_checklist.md` |
| `reference/*.md` | meta 字段映射、标定规则、输出契约、质量清单、故障排查（overrides 配方） |
| `examples/` | 合成输入样例（meta）与示例输出（`example_output/`，由 selfcheck 生成，非隐藏案例答案） |

## 复查配方（常见症状 → overrides）

- **数据整体偏移/缩放不对**：`{"x": {"range": [真实最小, 真实最大]}, "y": {"range": [...]}}`
  或给 `tick_values + tick_pixels`（见上例）。
- **曲线只恢复了一半/有离群点**：给 `legend_bbox`（图例框）与 `exclude_boxes`（图内文字/箭头区域），
  或把 `alpha_min` 降到 0.25、`perp_tol` 提到 55（JPEG）。
- **黑/灰系列把网格线也算进来**：看 `digitize_report.json.grid_lines` 是否包含网格行；
  若网格线是深灰（≈#888 以下）会漏检，用 `exclude_boxes` 框掉，或换用 meta 颜色之外最接近的深色。
- **两系列颜色太接近**：给其中一条更精确的 `series[i].color`（从 `palette_peaks` 里选）或
  看 `warnings` 中“nearly identical colours”。
- **竖棒值偏高**（带误差棒时）：确认 `stats` 里柱数；必要时 `exclude_boxes` 框掉误差棒帽，
  或 `series[].type` 改 `bar` 并 `chart_type: "bar"`。
- **柱图 x 写成数值而非类别**：`{"x": {"scale": "category", "categories": ["A","B","C"], "tick_pixels": [...]}}`。
- **堆叠柱读成总高**：`{"stacked": true}`。
- **纵轴 1 在底部**（框高比例反向）：`{"y": {"invert": true}}`。

## 限制

- 只处理 2D 折线图/散点图/竖棒图（含分组/堆叠柱、对数 y、框高比例 y、分类 x）；不做 3D、热图、
  饼图、多子图、照片级矢量化。
- 数据是像素估读：线条被遮挡（多系列重叠）、虚线/点线稀疏、JPEG 色偏、图例覆盖曲线等会降低精度；
  误差在所难免，报告里如实记录。
- 字体/字号/图例位置按 meta 与图像几何重建（字体用通用无衬线族），不保证与原绘图软件逐像素一致。
- 隐藏案例的 meta 字段布局未知：本包按 `reference/meta_schema.md` 的容错规则与自检案例验证，
  **未在平台隐藏案例上运行**；写 overrides 是设计内的一等公民，不是失败。
