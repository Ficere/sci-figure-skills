# meta.json 字段映射（容错解析）

`meta.json` 的字段名不由我们控制，`scripts/metaspec.py` 用归一化键名（小写、去空格/下划线/
连字符/点）匹配多种常见写法，全部归一到下面的内部 `spec`。未识别的键会被忽略，不报错。

## 内部结构

```
spec = {
  "case_id", "title", "chart_type": "line"|"bar", "stacked": bool,
  "x": AXIS, "y": AXIS, "series": [SERIES], "categories": [str]|None,
  "plot_bbox": [x0,y0,x1,y1]|None, "legend": {"location","bbox"},
  "output_contract": {...}, "warnings": [...]
}
AXIS   = {"label","unit","scale","ticks":[float],"tick_labels":[str],
          "tick_pixels":[float],"tick_labels_explicit":bool,"range":[min,max],
          "pixel_span":[p0,p1],"categories":[str],"invert":bool}
SERIES = {"name","type":"line"|"bar"|"scatter"|"step"|"area","color":(r,g,b),
          "color_hex","raw_color"}
```

## 轴

轴定义可出现在：

| 位置 | 例子 |
|---|---|
| 顶层 `x` / `y`（也认 `x_axis`、`xAxis`、`xaxis`、`horizontal`、`abscissa`、`横轴`、`x轴` 等） | `{"x": {"label":"Time (s)","scale":"linear","ticks":[0,2,4]}}` |
| `axes` / `axis` / `coordinate_system` 下的 `x`/`y` 键 | `{"axes": {"x": {...}, "y": {...}}}` |
| 列表形式且带身份键（`name`/`axis`/`which`/`orientation`/`type` = x/y） | `{"axes": [{"name":"y","scale":"log",...},{"name":"x",...}]}` |
| 顶层扁平键：`x`/`y` + 字段名 | `x_label`、`xLabel`、`x_scale`、`x_type`、`x_ticks`、`x_tick_pixels`、`x_range`、`x_lim`、`x_min`/`x_max`、`y_unit`… |
| 中文扁平键 | `横轴名称`、`横轴刻度`、`纵轴类型`、`纵轴范围`… |

轴字段（归一化键名）：

| 字段 | 认哪些键 |
|---|---|
| label | `label` `name` `title` `axis_label` `axis_name` `text` `caption` `lable` `display` `xlabel` `ylabel` `quantity` `variable_name` `轴名称` `名称` |
| unit | `unit` `units` `axis_unit` `单位`（若 label 未包含 unit，会拼成 `label (unit)`） |
| scale | `scale` `type` `axis_type` `kind` `mode` `axis_scale` `scale_type` `transform` `coordinate` `log_scale` `轴类型` `类型`；布尔键 `log`/`is_log`/`logarithmic` = true → log；`log_base`/`base` → log |
| ticks | `ticks` `tick_values` `tick_labels` `tick_positions` `tick_pixels` `tick` `marks` `刻度` `坐标刻度`… |
| range | `range` `limits` `lim` `bounds` `min_max` `extent` `domain` `span` `interval` `axis_range` `data_range` `lims` `范围`；或成对 `min`/`max`、`xmin`/`xmax`、`lo`/`hi`、`lower`/`upper` |
| pixel_span | `pixel_span` `pixels` `pixel_range` `px_range` `frame_pixels` `axis_pixels` `plot_pixels`（**坐标轴线的起止像素**，[p0,p1]） |
| categories | `categories` `category_labels` `cat_labels` `classes` `group_names` `类别`（在轴内或顶层） |
| invert | `invert` `inverted` `reversed`/`reverse` = true（纵轴 1 在底部时用） |

`scale` 取值识别：`linear`/`lin`/`线性` → linear；`log`/`log10`/`logarithmic`/`对数` → log；
`height_fraction`/`fraction`/`ratio`/`proportion`/`relative_height`/`frame_height`/`框高`/`比例`
→ height_fraction；`categorical`/`category`/`nominal`/`discrete`/`类别` → category。
默认 linear。

### 刻度（ticks）的多种写法

```jsonc
// 1) 纯数值列表（默认标签自动生成）
"ticks": [0, 2, 4, 6, 8, 10]
// 2) 字符串列表（数字字符串也可解析；非数字则视为分类轴）
"ticks": ["0", "0.5", "1.0"]   "ticks": ["10⁰","10¹","10²"]   "ticks": ["A","B","C"]
// 3) 带像素位置的字典列表（最可靠）
"ticks": [{"value": 0, "pixel": 119.5, "label": "0"}, {"value": 2, "pixel": 265.5}]
// 4) 值→像素映射（还能认 像素→值；靠“数值更规整”的那一侧判断方向）
"ticks": {"0": 119.5, "2": 265.5, "4": 411.5}      // 或 {"119.5": 0, ...}
// 5) {"values": [...], "positions": [...], "labels": [...]}
"ticks": {"values": [0,2,4], "positions": [119.5,265.5,411.5], "labels": ["0","2","4"]}
// 6) 单独的 tick_pixels 列表 + ticks 列表（按顺序配对）
"ticks": [0,2,4], "tick_pixels": [119.5,265.5,411.5]
```

- 刻度标签写成 `"10^2"`、`"10⁻²"`、`"10²"`、`"1e3"`、`"1,000"` 都能解析为数值；
  这些显式标签会原样用于 `figure.svg` 的刻度文字。
- 纯数值列表的标签是自动生成的：线性轴用 `%.6g`；对数轴用 `10⁰ 10¹ 10²` 上标形式。
- 给出 `tick_pixels` 时，**像素是原图像素坐标**；若整体落在 0–1（归一化比例），程序会自动乘以
  图像宽/高并记 warning。
- 若 `ticks` 是带 `pixel` 的字典列表，`_extract_ticks` 会同时填 `ticks` 与 `tick_pixels`。

### 范围（range）

`[min, max]`、`{"min":..,"max":..}`、`{"lo":..,"hi":..}`、`{"lower":..,"upper":..}` 皆可；
坐标轴范围通常就是坐标框对应的数值；若 meta 的 range 其实是“数据范围”而图有留白，
优先用刻度线匹配（见 calibration.md）或给 `tick_pixels`。

## 系列（series）

| 位置 | 例子 |
|---|---|
| 列表（键名 `series`/`datasets`/`curves`/`lines`/`bars`/`traces`/`legend`/`items`/`数据系列`/`系列`，或任意“dict 列表且同时含 name/label 与 color/type”） | `[{"name":"A","color":"#1f77b4","type":"line"}]` |
| 字典：名称 → 颜色或属性字典 | `{"A": "#1f77b4", "B": {"color": "#d62728", "type": "bar"}}` |
| 字符串列表 + 平行颜色/类型列表 | `{"series": ["A","B"], "colors": ["#1f77b4","#d62728"], "types": ["line","bar"]}` |

| 字段 | 认哪些键 |
|---|---|
| name | `name` `label` `series` `title` `legend` `key` `id` `display` `display_name` `curve` `trace` `名称` `图例` |
| color | `color` `colour` `line_color` `stroke_color` `hex` `rgb` `stroke` `fill` `c` `marker_color` `edge_color` `series_color` `color_hex` `pen` `颜色`；取值可为 `"#1f77b4"`、`"#f00"`、`[31,119,180]`、`"rgb(31,119,180)"`、`"blue"`、`"tab:blue"`、`"C0"` |
| type | `type` `chart_type` `kind` `plot_type` `style` `geometry` `form` `shape` `mode` `series_type` `marker_type` `类型` `图表类型`；`line`/`curve`/`折线`/`线`、`bar`/`column`/`竖棒`/`柱`、`scatter`/`point`/`marker`/`散点`、`step`、`area`、`errorbar`（按 line 处理） |
| stacked | 系列 dict 里出现 `stack`/`stacked`/`stack_group`/`stack_id` 或任意值含 `stack` → 堆叠 |

- 顶层图表类型键：`chart_type` `plot_type` `figure_type` `chart` `plot` `style` `form` `图表类型`；
  例如 `"bar"`、`"stacked_bar"`、`"line"`、`"scatter"`。`stacked`/`bar_mode: "stack"` 也可在顶层。
- meta 没写颜色时：按图中实际主色（`palette_peaks`）顺序取色，再退到 tab10 默认色，并记 warning。
- meta 写的颜色与图片实际色有偏差（命名色/JPEG 色偏）：匹配用实际色（`match_color`），
  **重绘优先用 meta 的十六进制颜色**（`color`）。

## 其他顶层键

| 字段 | 认哪些键 |
|---|---|
| case_id | `case_id` `caseId` `id` `task_id` `sample_id` `example_id` `figure_id` `name`（`case.json` 里的优先） |
| title | `title` `figure_title` `chart_title` `plot_title` `caption` `heading` `图题` `标题` |
| categories | `categories` `category_labels` `class_labels` `groups` `类别` |
| plot_bbox | `plot_area` `plot_box` `plot_frame` `axes_box` `axes_bbox` `frame` `pixel_box` `plot_bbox` `plot_rect` `绘图区` `坐标框`；`[x0,y0,x1,y1]`、`{x0,y0,x1,y1}`、`{left,top,right,bottom}` 皆可；全 ≤1 视为归一化比例 |
| legend | `legend` `legend_position` `legend_location`：字符串（`"upper right"`/`"lower left"`/…）或 `{"location": …, "bbox": [x0,y0,x1,y1]}` |
| output_contract | `output_contract` `outputs_contract` `contract`（也可在 `case.json` 里；每个字段 `{"value": "文件名", "required": true}` 或字符串） |

## `case.json`

- 提供 `case_id`、`output_contract`；若 `case.json` 里嵌套了 `meta`/`metadata`/`input_meta`/
  `chart_meta`/`spec` 且没有单独的 meta 文件，会被当作 meta 使用。
- `output_contract` 的每个字段在 `result.json` 里会被映射到对应产物：
  字段名/值含 `csv`/`data`/`table`/`series` → `data.csv`；含 `svg`/`figure`/`plot`/`redraw`/
  `vector`/`chart`/`image`/`fig` → `figure.svg`；含 `report`/`detail`/`log`/`info`/`diagnostic`
  → `digitize_report.json`；值若本来就是产物文件名则原样保留。

## overrides（`$W/digitize_overrides.json` 或 `--overrides FILE`）

overrides 在 meta 解析之后合并，字段优先于 meta；与 meta 同名即可覆盖：

```jsonc
{
  "case_id": "...", "title": "...", "chart_type": "bar", "stacked": false,
  "plot_bbox": [x0, y0, x1, y1],
  "categories": ["A","B","C"],
  "x": {"label": "...", "scale": "linear|log|category|height_fraction",
        "range": [min,max], "min": 0, "max": 10,
        "ticks": [0,2,4], "tick_values": [0,2,4], "tick_labels": ["0","2","4"],
        "tick_pixels": [119.5,265.5,411.5], "pixel_span": [p0,p1],
        "categories": ["A","B","C"], "invert": false, "unit": "..."},
  "y": { ... 同上 ... },
  "series": [{"name": "...", "color": "#1f77b4", "type": "line"}],
  "legend_bbox": [x0, y0, x1, y1], "legend_location": "upper right",
  "exclude_boxes": [[x0,y0,x1,y1], ...],
  "max_points": 800, "alpha_min": 0.35, "perp_tol": 40.0, "min_ink": 30.0,
  "diagnostics": true
}
```

- `series` overrides 按下标覆盖（也支持用 `name`/`color`/`type` 建立新条目）；只改给出的字段。
- `exclude_boxes` 里的像素在颜色匹配后先清除（图内批注、水印、误差棒帽、拼版残留等）。
- 所有像素坐标都是原图像素（若触发过自动降采样，meta/overrides 的像素坐标会按比例缩放）。
