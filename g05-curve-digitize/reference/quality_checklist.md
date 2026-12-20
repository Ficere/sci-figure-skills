# 质量清单与自检覆盖

## 交付前清单（每案例）

- [ ] `data.csv` 存在；表头 == `series,x,y`；每个 meta 系列都有行；y 全为有限数值；
      每个系列 x 升序；x/y 量级与轴刻度一致。
- [ ] `figure.svg` 存在；合法 XML；`viewBox`；含 `<text>` 的刻度标签、轴名、系列名；
      每个系列有 `data-series` 的 `<path>/<rect>/<circle>`；`raster_embedded=false`；
      没有 `<image>`/base64。
- [ ] `figure.svg` 的坐标轴范围/刻度/轴名/颜色/图例对应原图与 meta（肉眼或 Chrome 截图核对）。
- [ ] `result.json` 存在；`case_id` 正确；`status` 恰当；`output_contract` 每个字段映射到一个
      存在文件；`data_csv`/`figure_svg` 字段存在；`limitations` 如实。
- [ ] `digitize_report.json` 存在；`calibration` 方法可信（不是意外的 `normalized_frame`）；
      `warnings` 与 `limitations` 属实；`legend_boxes` 合理。
- [ ] `/app/output` 中只有 `.csv/.svg/.json`（没有诊断 PNG 或其它二进制）。
- [ ] 诊断叠加图里：绿框压住坐标轴、品红刻度与真刻度对齐、黑十字落在曲线上（或柱位）。

## 自检脚本（`scripts/selfcheck.py`）

纯标准库可跑（也可用带 Pillow 的 Python 跑，验证 Pillow 分支），156 项断言；
每次在 `--work` 目录下自造合成图（PNG，含抗锯齿线/柱/刻度/文字/图例/透明 RGBA），
调用真实 `digitize.py` 流水线并比对已知真值。**不涉及平台隐藏案例**。

| 案例 | 覆盖点 | 主要断言 |
|---|---|---|
| A 线条图（两系列 + 图例） | CLI 入口、坐标框自动检测、向外刻度、线性 x/y 标定、图例排除、可编辑 SVG、确定性 | y 误差 ≤ 1.6/100；x 覆盖 [0,10]；`detected_ticks`；2 条 `series-line`；两次 data.csv 字节一致 |
| B 对数 y 轴 | `log` 标定（刻度 1..1000）、上标刻度标签 | log10(y) 误差 ≤ 0.025；方法 `detected_ticks`；SVG 有 `10⁰`/`10³` |
| C 分组竖棒（分类 x） | 分类轴类别位置、柱高提取、分组柱、`data-bar` | 8 根柱值误差 ≤ 0.3；8 个 data-bar；类别标签在 SVG |
| D 框高比例 y | `height_fraction` 无刻度 → `height_fraction_frame` | 比例值误差 ≤ 0.012；方法正确 |
| E meta 变体 | 扁平键、tick 像素对、字典刻度、上标刻度、axes 列表、RGB 列表、overrides | 各字段解析与合并正确 |
| F 降级 | 缺图 / 坏图 | `status=degraded`；仅表头 CSV；有文字的 SVG；`errors` 含 decode |
| G overrides | `tick_values+tick_pixels`、`legend_bbox`、颜色 `#0000ff`→图中色 | 仍达 A 精度；方法 `meta_tick_pairs`；匹配色 #1f77b4、显示色 #0000ff |
| H 扩展名 | 所有输出目录只含 `.csv/.svg/.json` | — |
| I 去边框/向内刻度/网格/黑线+虚线 | 仅左+下轴、向内刻度、深灰网格排除、黑系列、虚线、穿过轴线的曲线（刻度缺失/假刻度） | 两系列 y 误差 ≤ 2.5（K）、≤ 2.5（D）；`grid_lines.rows` ≥3；图例被排除 |
| J 散点 | 标记团块中心、散点图例排除、SVG `<circle>` | 13 点全中；x 误差 ≤ 0.08、y ≤ 1.6；系列组内 13 个 circle |
| K 堆叠柱 | `stacked: true`、段高、SVG 堆叠 | 段高误差 ≤ 0.25；6 个 data-bar；warning 提及 stacked |
| L 无刻度/灰底/range 标定 | 无刻度线 → `meta_range`、非白背景 | y 误差 ≤ 1.2；方法 `meta_range`；背景 #f2f2f2 |
| M 透明 RGBA PNG | alpha=0 背景按白底合成 | 与 RGB 版相同精度；背景 #ffffff |

负例嵌入在 F（缺失图、损坏图）与 verify_outputs 类检查中。报告写 `selfcheck_summary.json`
（passed/total/failed/checks）。

## 已知未验证 / 局限

- **未在平台隐藏案例上运行**（隐藏输入不可见）；meta 字段布局按容错规则覆盖常见写法，
  完全陌生或字段缺失时靠 overrides 补。
- 真实绘图软件（matplotlib/seaborn/Origin 等）的线型差异（虚线、点线、标记、误差棒、
  半透明带）会降低采样密度或精度：本自检用合成图覆盖了实线/虚线/标记/柱/堆叠柱/误差棒
  帽（ad-hoc）、透明 RGBA、去边框、向内刻度、网格、灰底；未逐一验证每种软件的样式。
- JPEG 输入：有 Pillow 时无损；无 Pillow 时用内置基线解码器（4:2:0 色度上采样为最近邻，
  细线条颜色略偏，已用颜色微调与混合匹配吸收）；渐进式 JPEG 需要 Pillow 或外部转换器。
- 16 位/隔行 PNG 等非常见格式：内置解码器支持 16 位（取高字节），Adam7 隔行需 Pillow/转换器。
- 图内批注文字若与被测系列同色且连在曲线上，需 `exclude_boxes` 手动排除。
- 图例为圆点标记（散点图）时依赖右侧文字或 `legend_bbox`；纯色块图例无文字时可能漏检。
