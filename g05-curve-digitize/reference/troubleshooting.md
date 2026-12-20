# 故障排查（症状 → 诊断 → overrides 配方）

所有修正都写到 `$W/digitize_overrides.json` 再重跑 `digitize.py`；不要改输入文件，
也不要手改 `figure.svg`（每次重跑都会重写）。

## 1. 数值整体偏移/缩放不对

**看**：`digitize_report.json` 的 `calibration.x/y.method` 与 `frame_values`。

- `method=normalized_frame` → 没有数值信息：给 `range` 或 `ticks+tick_pixels`。
- `method=ticks_span_frame` → 假设首末刻度贴框，但原图有留白：给 `range`（坐标轴范围）或
  `tick_pixels`。
- `method=meta_range` 但曲线与真值有固定偏差 → meta 的 range 可能其实是数据范围：
  改用 `tick_pixels`（从原图量刻度位置，或用 `inspect_image.py` 的 `ticks_detected`）。
- `method=detected_ticks` 但 `residual` 偏大（> 1 px 等效）→ 刻度误匹配：直接给 `tick_pixels`。

```json
{"x": {"range": [0, 10]}, "y": {"range": [0, 100]}}
```

或从 `inspect_image.py` 的输出里取检出刻度位置：

```bash
python3 "$SKILL/scripts/inspect_image.py" --image "$IN/figure.png" --meta "$IN/meta.json" \
    --out "$W/image_report.json" | python3 -c "import json,sys; d=json.load(sys.stdin); print(d['ticks_detected'])"
```

```json
{"x": {"tick_values": [0, 2, 4, 6, 8, 10], "tick_pixels": [119.5, 265.5, 411.5, 557.5, 703.5, 849.0]},
 "y": {"tick_values": [0, 20, 40, 60, 80, 100], "tick_pixels": [559.5, 461.5, 363.5, 265.5, 167.5, 70.0]}}
```

> y 轴的 `tick_pixels` 与 `tick_values` 按“数值升序”书写最直观（上面即 0→559.5 … 100→70.0）；
> 写成降序也可以，程序按像素排序后与数值升序配对。

## 2. 坐标框没对准（诊断图绿框偏离坐标轴）

- 给 `plot_bbox: [x0, y0, x1, y1]`（原图像素：左、上、右、下）。
- 或给 `x.pixel_span: [左轴像素, 右端像素]`、`y.pixel_span: [上端像素, 下端像素]`。
- 常见原因：坐标轴是彩色/浅灰（未进暗色掩码）、图中有等长黑线（如深色曲线横跨全图）、
  标签/边框与轴线粘连。

## 3. 某系列 0 个点

**看**：`warnings`（"matched no pixels with …" / "no usable colour"）、`palette_peaks`。

- meta 颜色名/值与图差太多 → 从 `palette_peaks` 里选对应主色覆盖：

```json
{"series": [{"name": "A", "color": "#1f77b4"}, {"name": "B", "color": "#d62728"}]}
```

- 颜色匹配把抗锯齿边缘漏掉（细线、JPEG）→ 降低 `alpha_min`（0.25）、提高 `perp_tol`（55）。
- 系列实际是竖棒却标了 line（或反之）→ `series[].type` 改成正确类型。
- 图例框误吞了曲线区域 → 去掉 `legend_bbox` 重试，或只框住图例小矩形。

## 4. 曲线上有离群点 / 多了水平小段

**看**：图例框（橙色）是否覆盖图例色块与右侧文字；图内是否有文字/箭头/水印。

- 手动指定图例框：`{"legend_bbox": [x0, y0, x1, y1]}`（框住色块+文字即可，宁可略小）。
- 图内批注：`{"exclude_boxes": [[x0,y0,x1,y1], ...]}`（像素坐标）。
- 单系列图例在角落且文字很短未被识别 → 直接给 `legend_bbox`。

## 5. 黑/灰系列把网格线或坐标轴算进数据

- 浅灰网格（alpha < 0.35）默认不会匹配；深灰网格若被识别为"网格行"会排除
  （看 `report.grid_lines.rows` 是否包含）。漏检时用 `exclude_boxes` 框掉那几行，
  或把 `alpha_min` 提到 0.5 让浅灰网格失效。
- 坐标轴本身已在框内边缘 2 px 排除；若图有额外内框/参考线，用 `exclude_boxes`。

## 6. 两系列颜色太接近/几乎相同

- `warnings` 会提示 "nearly identical colours"；从 `palette_peaks` 里取更精确的实际色
  （比如两个蓝仅略有差别）分别覆盖 `series[].color`。
- 或提高 `perp_tol` 无助于区分时，可减小 `perp_tol`（如 25）让匹配更严格。

## 7. 竖棒图

- **柱值偏高**（带误差棒）：引擎已用"柱体宽度 ≥ 60% 的最上一行"忽略须线/帽；
  若帽特别宽或柱体很窄，用 `exclude_boxes` 框掉须线区域（柱上方一条窄带）或把
  `series[].color` 指向柱体色。
- **x 写成数值而不是类别**：

```json
{"x": {"scale": "category", "categories": ["A","B","C","D"],
       "tick_pixels": [211.25, 393.0, 575.75, 758.0]}}
```

- **堆叠柱读成总高**：`{"stacked": true}`（meta 有 `stacked: true`/`bar_mode: "stack"` 时自动）。
- **分组柱的 x 偏移**：同组多根柱按中心聚合为同一组，x 取组中心；若组内间隙很大导致拆成多组，
  可在 overrides 里给 `x.tick_pixels` 并设 `scale: "category"`，把每组对齐到类别中心。
- **柱子从 y=0 还是框底起算**：轴范围内包含 0 时按 y=0；不含 0（如 y 从 2 开始）时按框底。

## 8. 对数轴

- 确认 `y.scale == "log"`（meta 里 `log: true`、`scale: "log"`、`y_type: "log"` 都可）。
- 刻度值必须 > 0；给 `ticks: [1, 10, 100, 1000]` 或 `range: [1, 1000]`。
- `data.csv` 写真实数值；SVG 刻度默认 `10⁰ 10¹ 10² 10³`；想用 meta 的标签（如 `0.01/0.1/1`）
  就显式给 `tick_labels`。
- 对数轴上的竖棒：柱底按框底算（不能取 log(0)）。

## 9. height_fraction（框高比例）纵轴

- meta 写 `"scale": "height_fraction"`（或 `type: "fraction"`/`"ratio"`/`"proportion"`）。
- 默认框底=0、框顶=1；若原图 1 在底部（y 向下增大）→ `{"y": {"invert": true}}`。
- meta 给了比例刻度值 → 会按刻度拟合；没给 → `height_fraction_frame`。

## 10. 散点图

- meta `type: "scatter"`（或 `"marker"`/`"point"`/`"散点"`）。
- 每个独立团块的中心取一个点；图例若为圆点标记，靠右侧文字/`legend_bbox` 排除。
- 标记连成一片（点太密）会被视为一个大团块 → 可 `exclude_boxes`/调 `min_ink` 无用；
  这是分辨率限制，在报告中如实记录。

## 11. `verify_outputs.py` FAIL

- `svg contains x/y axis label` → meta 的轴名没进 SVG：检查 `read_case.py` 解析出的 `x.label`；
  meta 里轴名键名可能不标准，用 overrides 给 `{"x": {"label": "…"}}`。
- `svg legend/text contains every series name` → meta 系列名与 CSV/图例不一致（检查 overrides
  `series[].name` 是否改过）。
- `all meta series present in data.csv` → 某系列 0 点，看第 3 节。
- `contract field … mapped` → `case.json` 的 `output_contract` 字段名/值与产物对不上：
  在 `result.json` 里该字段会映射到 `data.csv`/`figure.svg`/`digitize_report.json`；
  若契约要求了别的产物，检查 `case.json` 的 `value` 是否就是这些文件名。
- `output dir contains only .csv/.svg/.json` → 把诊断图/验证输出移到 `$W`（`verify_outputs.py`
  加 `--work "$W"` 就不会把 `verify_outputs.json` 写进 `$O`）。

## 12. 图像读不出来（degraded）

- **看** `result.json.errors` 与 `digitize_report.json.warnings`。
- 若是 `cannot decode … (format)`：检查输入是否其实是 JPEG 但扩展名不符（按魔数识别，一般没问题）、
  是否为渐进式 JPEG（无 Pillow 时需外部转换器）、是否损坏。
- 没有 Pillow 时确认 `probe_env.py` 里 `stdlib-jpeg` 路径存在（内置解码器）或
  `external_tools` 里有 sips/magick/convert/ffmpeg。
- 降级时仍会交 `result.json` + 仅表头 `data.csv` + 仅坐标轴 `figure.svg`；把此情况写进
  `result.json.limitations`（引擎已自动写）。
