# 要求 JSON：规范字段与容错读法

隐藏案例的字段命名可能不同；`scripts/spec_utils.py` + `export_artwork.resolve_requirements()`
先做键归一化（小写、去分隔符、常见中文键翻译），再按别名查找。**任何未识别的键会出现在
`requirements.unmapped_keys` 与 `preflight.unmapped_requirements`**，不会被静默丢掉。

## 规范字段

| 规范键 | 含义 | 常见别名（示意） | 单位/取值 |
|---|---|---|---|
| `file_name` | 导出文件名 | `filename`, `output_file`, `target_file`, `output_name` | 含扩展名与否均可；缺扩展名时按格式补 |
| `format` | 目标格式 | `target_format`, `file_format`, `file_type`, `export_format` | `TIFF`/`PDF`/`EPS`；缺省从 `file_name` 扩展名推断 |
| `width_mm` | 物理宽 | `width_mm`, `figure_width_mm`, `physical_width_mm`, `width_cm`, `width_in`, `width_inches`, `figure_width` | mm；`_in/_cm` 字段自动换算；裸数字 >20 视为 mm，≤20 视为 inch |
| `height_mm` | 物理高 | 同上 `height*` | 同上 |
| `dpi` | 分辨率 | `resolution`, `resolution_dpi`, `target_dpi`, `ppi` | 数值或 `[x,y]`；同时用于像素尺寸与 TIFF 标签 |
| `color_mode` | 颜色模式 | `colour_mode`, `colorspace`, `color_space`, `color`, `image_mode` | TIFF: `RGB`/`L`(灰度)/`RGBA`/`LA`/`CMYK`/`1`；PDF/EPS: `RGB`/灰度/`CMYK` |
| `compression` | 压缩 | `tiff_compression`, `compress`, `compression_type` | TIFF: `none`/`lzw`/`deflate`/`packbits`/`jpeg`；`adobe_deflate`→`deflate` |
| `font` | 字体族 | `font_family`, `font_name`, `required_font`, `fonts`（数组或逗号串） | 字符串/数组；第一个为要求字体 |
| `font_embed` | 是否要求嵌入字体 | `embed_font`, `embed_fonts`, `font_embedded`, `font_embedding` | bool，或 `embedded`/`none`/`outline` |
| `transparent` | 透明背景 | `transparency`, `transparent_background`, `background_transparent` | bool；`background:"transparent"` 也会推出 true |
| `background` | 背景色 | `background_color`, `bg_color`, `facecolor` | 颜色字符串；`transparent/none` 归并到 `transparent` |
| `line_width_pt` | 所有线宽精确值 | `line_width`, `linewidth`, `stroke_width`, `all_line_width_pt` | pt |
| `min_line_width_pt` | 最小线宽 | `min_line_width`, `min_linewidth`, `minimum_line_width`, `min_stroke_width` | pt（`_mm` 自动换算成 pt） |
| `min_font_size_pt` | 最小字号 | `min_font_size`, `min_fontsize`, `minimum_font_size` | pt |
| `max_file_size_bytes` | 文件大小上限 | `max_file_size_kb/mb/bytes`, `max_size_kb/mb`, `file_size_limit`, `size_limit` | 后缀 kb/mb/bytes 或字符串 `"2 MB"` |
| `keep_vector` | 保留矢量 | `preserve_vector`, `vector_output`, `vector_only` | bool/字符串 |
| `size_tolerance_mm` | 尺寸容差 | `size_tolerance`, `tolerance_mm` | 默认 0.2 mm |
| `case_id` | 案例号 | `task_id`, `instance_id`, `sample_id` | 若 `/input/case.json` 有则以它为准 |

## 嵌套与数组写法（都已支持）

```json
{ "requirements": { "file_name": "fig.tif", "resolution": [600, 600],
                    "figure_size": [100, 70], "unit": "mm",
                    "color_space": "grayscale", "compression": "deflate",
                    "line_width_pt": 0.8, "font": "Arial", "max_file_size": "2 MB" } }
```

- 容器键：`figure_size` / `physical_size` / `size_mm` / `dimensions` / `output_size` /
  `page_size` / `canvas_size` / `figure_dimensions`，值可为 `[w,h]` 或 `{"width":..,"height":..}`。
- 单位来自 `unit` / `size_unit` / 容器键后缀（`_mm`/`_cm`/`_in`）或值里的字符串（`"85 mm"`）。
- `resolution: [x, y]` 取 x 方向作为 dpi；`resolution: {"x": 600, "y": 600}` 也支持。

## 遇到未识别字段怎么办

1. 先跑 Step 2 的检查片段，看 `unmapped_keys` 以及关键字段是否为 `null`。
2. 在 `/app/work/requirements.resolved.json` 写一份**规范键版本**（可保留原文件），例如：
   ```json
   { "file_name": "...", "format": "TIFF", "width_mm": 85, "height_mm": 60,
     "dpi": 600, "color_mode": "RGB", "compression": "LZW",
     "font": "Arial", "font_embed": true, "transparent": false,
     "min_line_width_pt": 0.5, "max_file_size_bytes": 2097152 }
   ```
3. 用这份文件作为第一个参数重跑 `export_artwork.py`；`preflight.required` 会来自规范键。
4. 在报告里写明"原字段 X 映射到规范键 Y"，不要伪造 measured。

## 规格自相矛盾时

- `transparent: true` + `color_mode: RGB`（TIFF）：两者不可兼得。脚本优先保留透明度
  （输出 RGBA 并在 `color_mode` 上如实 fail），除非把 `transparent` 设为 false。
  根据 task.md 的优先级决定；不要改 `preflight` 的 pass 值骗过检查。
- `compression: lzw` 但 Pillow 不支持：降级 deflate 并让 `compression` fail（或换环境）。
- PDF 要求 `CMYK` 但没有 ghostscript：导出 RGB PDF，`color_mode` 如实 fail，并记录原因。
