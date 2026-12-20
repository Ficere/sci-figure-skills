# 坐标框检测、刻度识别与像素→数值标定

## 1. 坐标框（plot frame）

来源优先级：`overrides.plot_bbox` > `meta.plot_bbox`（含归一化 [0,1] 自动缩放）>
自动检测 > 兜底（非背景像素外接框 / 默认居中方框，会告警并置 `status=partial`）。

自动检测（`digitlib.detect_dark` + `find_lines` + `select_frame`）：

1. 暗色掩码：亮度 < 95 且色度 < 60（含黑/深灰），坐标轴线通常如此。
2. 逐行/逐列找连续暗像素长段（允许 1–2 像素断口，比如曲线穿过坐标轴的位置），
   把相邻行/列的同位置长段合并成"线"；同一位置被断开的共线段再按小间隙合并。
3. 横向长线（长度 ≥ max(0.15·W, 30)）取最下者为底轴，最上且与底轴同跨度的为上轴；
   纵向长线取最左者为左轴、最右且同跨度的为右轴。
4. 组合：框的 x 跨度取底轴/上轴的水平范围，y 跨度取左轴/右轴的垂直范围；
   左轴与底轴交点不一致（> 6% 跨度）时优先用各自的跨度。
5. 只画左轴+底轴（despine）、只画底轴或只画左轴也能处理（缺的一边由另一条轴线的
   起止点补）。四条轴都没有时会尝试用暗线段候选或非背景外接框兜底。

`meta`/`overrides` 给了 `pixel_span`（轴线起止像素）时，会覆盖框对应边的坐标（若与自动检测
相差 > 8% 会记 warning）。

## 2. 刻度线识别（tick marks）

在框的基础上找**短小的暗色线段**：

- x 轴：底轴线外侧上方/下方若干行（向外 1–16 px；若向外找不到 ≥2 个则尝试向内），
  逐列找从轴线开始的连续暗像素（起点允许 2 px 偏移，起点后至少 2 像素长）；
  相邻列合并成簇（宽 ≤ 8 px），簇中心 = 刻度像素位置，簇最大长度 = 刻度长度。
- y 轴：同理在左轴线外侧/内侧逐行扫描。
- `ticks_detected` 写入报告（原始位置与长度）。刻度太短（< 2 px）、被曲线/图例覆盖、
  或图里根本没有刻度线时，`detected_ticks` 可能为空或不完整——进入下一步的容错匹配。

## 3. 标定（像素 → 数值）

每个轴独立，按下面优先级选方法（`calibration.x/y.method` 会写进报告）：

### 3.1 `meta_tick_pairs`（最可靠）

meta/overrides 同时给了 `ticks`（数值）与 `tick_pixels`（同长度）时直接用所有成对点做
最小二乘：线性轴拟合 `value = a·pixel + b`，对数轴拟合 `log10(value) = a·pixel + b`。
`residual` 是变换空间最大残差。斜率符号异常（x 轴 a≤0 或 y 轴 a≥0）会记 warning（仍使用）。

### 3.2 `detected_ticks`（图像刻度线 + meta 刻度值）

- 把所有检出的刻度位置排序；x 轴按像素升序 ↔ 数值升序配对；y 轴按像素降序 ↔ 数值升序配对
  （即下小上大）。先试"全部数值 ↔ 全部检出刻度"的所有子集（若检出多了：小刻度/杂散刻度，
  优先用较长刻度的子集；组合数 > 60000 时退化为等距抽样）。
- 若完整匹配残差 > 2 px：再尝试丢 1–2 个刻度/数值（`m = k-1, k-2` 的子集 × 连续数值段），
  容忍曲线穿过轴线造成的假刻度、被遮挡造成的缺失刻度。
- 每个候选拟合按以下顺序打分（取最大）：
  1. **匹配的数值个数**（越多越好）；
  2. **回代一致性**：所有刻度值经拟合预测的像素落回某个检出刻度（±3 px）的个数；
  3. **与 meta range 的一致性**（若能推得框边数值）：预测框边值与 `range` 的相对偏差越小越好；
  4. **残差**（像素单位）越小越好。
- 只接受残差 ≤ 2 px（变换空间）/ 相对跨度 ≤ 3% 的拟合；否则记 warning 并回退到 3.3。
- 验收后 `tick_pairs` 记录实际用到的（像素, 数值）对，`residual` 为变换空间最大残差。

### 3.3 `meta_range`

只给范围时：x 轴 `range[0] → x0`、`range[1] → x1`；y 轴 `range[0] → y1（框底）`、
`range[1] → y0（框顶）`；对数轴取 `log10` 线性插值。
**注意**：若 meta 的范围其实是"数据范围"而不是"坐标轴范围"（图有轴留白），这一映射会有系统偏差；
这时应优先用刻度线（3.2）或 overrides 的 `tick_pixels`，或直接给 `range` 为坐标轴范围。

### 3.4 `height_fraction_frame`

纵轴 `scale` 为 `height_fraction`（按坐标框高度比例）且没有可用刻度/范围时：
框底 = 0、框顶 = 1 线性映射；`invert: true` 反转为框底 = 1、框顶 = 0。
若 meta 同时给了刻度则走 3.1–3.3（刻度值就是比例值）。

### 3.5 `ticks_span_frame`（回退，会告警）

只有刻度值、没有像素位置也没有范围：假定最小/最大刻度正好贴在坐标框两端。
若原图轴有留白（matplotlib 默认 5%）会有误差；建议补 `range` 或 `tick_pixels`。

### 3.6 `normalized_frame`（最后回退，会告警）

没有任何数值信息：数值 = 框内归一化坐标（0–1），x 轴左 0 右 1、y 轴下 0 上 1。
必须补 overrides 才能得到真实单位。

## 4. 分类 x 轴（`scale: "category"`）

- 类别名称来自 `x.categories`（或 `x.tick_labels` / 字符串 `x.ticks`）。
- 类别像素位置：`x.tick_pixels`（同长度）→ 检出的刻度线（数量一致时全部用；多了取最长的若干并排序）
  → 均匀分布（`x0 + (i+0.5)·(x1-x0)/n`）。
- 折线/散点：`x` 像素 → 最近的类别名；竖棒：每个柱组的中心像素 → 最近的类别名。
- `data.csv` 的 `x` 写类别名字符串；`figure.svg` 的 x 刻度就是这些类别。
- 类别轴不做数值拟合，报告里 `calibration.x.method = "category_positions"`。

## 5. 数值与格式

- `data.csv` 的数值统一 `%.6g`（整数样值直接写整数）。
- 对数轴：`data.csv` 写真实数值（如 `0.0123`、`1000`）；`figure.svg` 刻度标签默认 `10⁰ 10¹ 10²`
  （meta 显式给 `tick_labels` 时原样使用）。
- `y` 为 `height_fraction` 时 `data.csv` 写比例值（如 `0.42`），`figure.svg` 纵轴范围 0–1。

## 6. 如何看诊断

`$W/diagnostic_overlay.png`：绿框 = 坐标框；品红短线 = 检出刻度；橙框 = 图例框；
红框 = overrides `exclude_boxes`；黑色十字 = 恢复出的点（折线/散点按数据值反算回像素；
竖棒在轴下方标记柱中心）。若绿框没压住轴线、品红刻度与真刻度错位、或黑十字偏离曲线，
就按 SKILL.md 的 overrides 配方修正后重跑。

`$W/diagnostics.json` 与 `$O/digitize_report.json` 包含：

- `frame`：`{x0,y0,x1,y1,source}`（source = auto | meta_or_override | ink_bbox | default）
- `calibration.x/y`：`{scale, method, a, b, residual, frame_values, pixel_span,
  tick_pairs: [[pixel,value],...], detected_ticks}`
- `ticks_detected.x/y`：检出刻度位置
- `palette_peaks`：框内主色及像素计数（挑系列真实颜色时用）
- `series[]`：名称、类型、显示色 `color`、匹配色 `match_color`、点数/柱数、连通域统计
- `legend_boxes`、`excluded_boxes`、`grid_lines`、`warnings`、`limitations`、`timing_sec`

残差单位提示：线性轴是数值单位（残差 / |a| ≈ 像素误差）；对数轴是 log10 单位
（残差 / |a| ≈ 像素误差）。
