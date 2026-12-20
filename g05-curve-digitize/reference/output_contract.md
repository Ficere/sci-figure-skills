# 输出契约（/app/output）

`digitize.py` 总是产生下列 4 个文件（除非进程被强杀；即使异常也会写兜底 `result.json`）。

## 1. `data.csv`

- 表头固定：`series,x,y`（小写、无空格）。
- 每行一条记录：
  - 折线/散点：一个采样点；`x` 为该点横轴数值（分类轴时为类别名）。
  - 竖棒：一根柱；`x` 为该柱所属组/类别的数值或类别名；`y` 为柱顶值（堆叠柱为**该段**高度）。
- 系列名逐字来自 meta 的 `name`（CSV 转义由标准 `csv` 模块处理）。
- 行顺序：按 meta 的系列顺序，系列内按 x 升序；数值格式 `%.6g`（整数样值写整数）。
- 不写 NaN/inf；没有数据时只写表头。
- 多曲线在 x 像素分辨率上采样（最多 `max_points`，默认 800/系列；等距抽稀并保留首尾）。

## 2. `figure.svg`

- 根：`<svg xmlns="http://www.w3.org/2000/svg" width height viewBox="0 0 W H"
  font-family="..." version="1.1">`；`W/H` = 原图尺寸（必要时为容纳轴标签/标题扩展）。
- `<title>`、`<desc>`、`<metadata>`（JSON：来源图像、skill 版本、两轴标定方法、
  系列点数，说明“数值为像素估读”）。
- 全部标签为 **`<text>`**：刻度标签、轴名（y 轴轴名用 `transform="rotate(-90 …)"`，仍是文本）、
  图例文字、标题。没有把文字转成路径。
- 数据对象（按系列，`data-series="名称"`）：
  - 折线/阶梯/面积：`<path class="series-line" data-role="data-object" data-points="N"
    d="M x y L x y ..." fill="none" stroke="颜色" .../>`；
  - 散点：`<g class="series-points" data-role="scatter"><circle cx cy r/></g>`；
  - 竖棒：每根柱一个 `<rect class="data-bar" data-role="bar" x y width height fill=颜色/>`
    （堆叠柱按系列顺序自基线向上累加）。
- 轴：`<g id="axes">` → `<rect id="plot-frame">`、`<g id="x-ticks">`/`<g id="y-ticks">`
  （每刻度 `<line>` + `<text>`）、`<text id="x-axis-label">`、`<text id="y-axis-label">`。
- 图例：`<g id="legend">` → 底框 `<rect>` + 每系列色标（line/rect/circle）+ `<text>`。
  位置来自 meta `legend.location` 或自动检测到的图例位置（缺省 upper right）。
- **不含** `<image>`、`data:image`、base64、外链；不引用外部资源。
- 坐标几何：坐标框沿用原图框像素位置；刻度/数据点由 `data.csv` 数值经标定反算，因此图与表一致。

## 3. `result.json`

```jsonc
{
  "case_id": "…",                     // case.json 优先，其次 meta，再次无扩展名的图片文件名
  "status": "completed|partial|degraded|error",
  "skill": {"name": "curve-image-digitizer", "version": "1.0"},
  "outputs": {"data_csv": "data.csv", "figure_svg": "figure.svg", "report": "digitize_report.json"},
  "data_csv": "data.csv",             // 固定字段
  "figure_svg": "figure.svg",         // 固定字段
  "<output_contract 里的每个字段>": "对应产物文件名或原值",   // required=true 且文件不存在会记入 errors
  "files": ["data.csv", "digitize_report.json", "figure.svg"],
  "absolute_paths": {"data.csv": "/app/output/data.csv", …},
  "summary": {"series": [...], "calibration": {...}, "frame": {...}, "svg": {...},
              "status": "...", "timing_sec": 0.4},
  "limitations": ["Recovered values are estimates read from the raster image; …", …],
  "errors": ["…"]                     // 仅在有错误时出现
}
```

- `status`：
  - `completed`：图像已解码、两轴标定可用（非 fallback）、meta 系列均有数据；
  - `partial`：某系列 0 点 / 仅有刻度值贴框或归一化标定 / 坐标框为兜底 / meta 无系列；
  - `degraded`：图像不可解码或缺失 → 空 `data.csv` + 仅坐标轴的 `figure.svg`；
  - `error`：`digitize.py` 未预期异常时的兜底（仍写出 `result.json`）。
- 契约字段映射：见 meta_schema.md 末尾。`data_csv`/`figure_svg` 始终存在（即使契约用了别的名字）。

## 4. `digitize_report.json`

```jsonc
{
  "case_id": "...", "status": "...",
  "image": {"path": "...", "width": 900, "height": 640, "format": "PNG", "decoder": "stdlib-png"},
  "meta_keys": [...],
  "frame": {"x0":..,"y0":..,"x1":..,"y1":..,"source": "auto"},
  "background": "#ffffff",
  "calibration": {"x": {"scale","method","a","b","residual","frame_values",
                        "pixel_span","tick_pairs","detected_ticks"}, "y": {...}},
  "ticks_detected": {"x": [...], "y": [...]},
  "palette_peaks": [{"color": "#1f77b4", "count": 1234}, ...],
  "series": [{"name","type","color","match_color","points","bars","stats"}],
  "legend_boxes": [[x0,y0,x1,y1]], "legend_location": "upper right",
  "excluded_boxes": [...],
  "grid_lines": {"rows": [...], "cols": [...]},
  "svg_stats": {"text_elements": 16, "vector_elements": 19, "raster_embedded": false, "bytes": 21619},
  "warnings": [...], "limitations": [...], "timing_sec": 0.42,
  "skill": {"name": "curve-image-digitizer", "version": "1.0"}
}
```

- `limitations` 至少两条固定声明：估读性质、样式重建差异；可按情况追加。
- 该文件也复制到 `$W/diagnostics.json`，供工作目录里的复核。

## 5. 工作目录产物（不在 /app/output）

- `diagnostic_overlay.png`：原图 + 坐标框（绿）/刻度（品红）/图例框（橙）/排除框（红）/
  采样点（黑十字）。
- `diagnostics.json`：同 `digitize_report.json`。
- `case_brief.json`（read_case.py）、`image_report.json`、`inspect_overlay.png`（inspect_image.py）、
  `env_report.json`（probe_env.py）、`verify_outputs.json`（verify_outputs.py）。

## 6. 提交包（Skill 自身）的文本限制

- 只收 UTF-8 文本：`.md/.txt/.json/.yaml/.csv/.py/.svg/.html` 等；不含二进制/图片/PDF。
- ≤ 50 个文本文件；单文件 ≤ 500 KB；总计 ≤ 2 MB。
- 本包不含任何 `.png/.jpg`：自检用的合成图由 `scripts/selfcheck.py` 在运行时生成到工作目录；
  `examples/example_output/` 里只有文本产物（`data.csv`、`figure.svg`、`result.json`、
  `digitize_report.json`、`README.md`）。
