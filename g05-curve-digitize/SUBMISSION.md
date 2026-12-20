# SUBMISSION — curve-image-digitizer（科研绘图 · 曲线图片的数据恢复与可编辑重绘）

公开作品目录：https://github.com/Ficere/sci-figure-skills/tree/main/g05-curve-digitize

## 好任务

**面向什么任务**：整理历史研究资料时常常只剩一张曲线图（PNG/JPG）和一份 `meta.json`
（坐标刻度、轴类型 linear/log/按坐标框高度比例、轴名称、各系列名称/颜色/图表类型）。
本 Skill 面向其中的「**恢复可辨认的数据 + 重绘可编辑矢量图**」这一类：读取曲线图与 meta，
完成像素→数值标定、按颜色分离系列、提取曲线点或竖棒高度，产出
`data.csv`（表头固定 `series,x,y`）、`figure.svg`（文字是 `<text>`、数据对象是真实矢量）和
平台约定的 `result.json`。适用对象是二维折线图/散点图/竖棒图（分组柱、堆叠柱、分类 x 轴、
对数 y 轴、坐标框高度比例 y 轴、带图例/网格线/误差棒的常见科研图）。期望产出是**能复核的数据表 +
能继续改坐标轴/配色/字体的矢量图 + 标定与限制说明**。

**明确不处理**：任意自然照片、概念插画、复杂工程图的矢量化；3D 图、热图、饼图、多子图拼版；
把原 PNG/JPG 位图嵌进 SVG 冒充矢量；找回“测量当年的原始记录”（只做图像估读，并在
`digitize_report.json`/`result.json` 如实写明）；不替用户编造缺失数据。

**为什么值得做**：只剩图片的数据恢复是论文返修、补充材料整理、旧课题复现中的高频刚需；
手工在图上读点既慢又不可复核，直接把图片贴进 SVG 又无法改样式。把"标定 → 分离 → 读数 →
重绘 → 校验"做成确定性、带诊断与降级、可写 overrides 修正的流水线，产出的数据表可复核、
矢量图可继续用于改字号/配色/坐标轴，比"给建议"或"凭视觉估几个数"更可靠、可复用。

## 好作品

**设计**：Skill 包只含 UTF-8 文本（`SKILL.md` + `digitize.py` + `scripts/` + `reference/` +
`examples/` + `SUBMISSION.md` + `GITHUB_URL.txt`；约 20 个文本文件、合计 < 400 KB，无任何
二进制/图片）。运行时一条命令 `python3 /skills/weekly-skill/digitize.py <图片> <meta.json> <输出目录>`。

- **`SKILL.md`**：frontmatter（`name`/`description` 含中英文触发词）；不变量（7 条）；运行契约；
  Step 0–6 工作流（probe_env → read_case → inspect_image + digitize → 看诊断叠加图与报告 →
  写 overrides 迭代 → verify_outputs 门禁 → 终检）；标定/提取规则摘要；输出契约；
  异常降级表；overrides 配方；文件分工；限制。
- **`digitize.py`**（根目录入口，任务指定的调用名）：解析参数/自动发现输入 → 调用核心库；
  任何未预期异常时兜底仍写 `result.json`（status=error）+ 空 `data.csv` + 占位 SVG；退出码 0 并打印摘要。
- **`scripts/metaspec.py`**：容错解析 `meta.json`/`case.json`。轴定义可在顶层 `x`/`y`、`x_axis`、
  `axes` 字典/列表、扁平键（`x_label`/`x_ticks`…）、中文键（`横轴名称`…）；刻度支持数值列表、
  字符串列表、`{value,pixel,label}` 字典列表、值→像素映射、`{values,positions,labels}`、
  单独 `tick_pixels`；范围支持 `[min,max]`/`{min,max}`/`lims`；系列支持字典列表/名称→颜色映射/
  字符串列表+颜色列表；颜色支持 hex/rgb/颜色名/tab:C0；识别 `chart_type`、`stacked`、`categories`、
  `plot_bbox`、`legend`、`output_contract`，并合并 `digitize_overrides.json`。
- **`scripts/digitlib.py`**（核心）：
  - 坐标框：暗色掩码 + 行/列长线段检测（允许小断口并合并被曲线打断的共线段）→ 底/顶/左/右轴；
    支持只画左+下轴的图；meta/overrides 的 `plot_bbox`/`pixel_span` 优先；兜底告警。
  - 刻度线：沿轴内外侧扫描短竖线/横线并聚类（最短 2 px；向外优先，找不到则向内）。
  - 标定（按优先级）：`meta_tick_pairs` > `detected_ticks`（全/子集匹配，按“匹配数→回代命中数→
    与 range 一致性→残差”打分，容忍小刻度、假刻度、缺失刻度，残差 > 2 px 拒绝）> `meta_range`
    > `height_fraction_frame` > `ticks_span_frame` > `normalized_frame`（后两者告警）；
    linear 用 `value~pixel`、log 用 `log10(value)~pixel`；分类轴按类别像素位置映射。
  - 颜色与匹配：从框内主色峰（`palette_peaks`）把 meta 颜色向实际像素色微调（hex 保留供重绘，
    `match_color` 用于匹配；命名色按色相+饱和度匹配；匹配不到像素时按色相重试）；背景取框内众数色；
    **背景-系列色线性混合模型**（alpha ≥ 0.35、垂直距离 ≤ 40）吸收抗锯齿与 JPEG 色偏；
    深灰网格线按行/列自动检测并排除。
  - 图例：连通域中找短水平色块组（多系列同 x 区间纵向排列；散点图的孤立标记；角落色块+右侧
    深色文字），把色块右侧文字一起框出并整框排除；`legend_bbox` 可覆盖。
  - 提取：run-based 8 连通域；折线按列取最近颜色像素、同列多簇取最大簇中位数、有主线时丢弃
    紧凑小块（批注/孤立标记）、最多 800 点等距抽稀（保首尾）；散点取团块中心；竖棒每团块一柱，
    柱顶取“宽度 ≥ 柱体宽 60% 的最上一行”避开误差棒须线/帽，按柱中心聚合分组，堆叠模式按段高，
    分类轴映射类别名；柱中心/宽度来自柱体行宽。
  - 输出：`data.csv`、`figure.svg`、`digitize_report.json`、`result.json`（契约字段按名/值
    映射到产物文件名，`required` 缺失记 errors）；`diagnostic_overlay.png`/`diagnostics.json`
    写工作目录；> 3 MP 自动降采样并缩放 meta 像素坐标。
- **`scripts/svgplot.py`**：可编辑 SVG 渲染——`<text>` 刻度/轴名（y 轴 `rotate(-90)` 仍是文本）/
  图例/标题；`<path class="series-line" data-series>`、`<rect class="data-bar" data-series>`、
  `<circle>`；数据点由 `data.csv` 数值经同一标定反算（图与表一致）；`<metadata>` 记来源与标定；
  图例位置沿用 meta/检测；画布按需扩展以容纳标签；**无 `<image>`/base64/文字转路径**。
- **`scripts/imgio.py`**：纯标准库 PNG 解码（8/16 位；灰度/RGB/调色板/灰度+α/RGBA；透明按白底
  合成；1/2/4 位；非隔行）+ PNG 编码；颜色解析/混合/亮度工具；JPEG 级联加载
  （Pillow → 内置基线解码器 → sips/magick/convert/ffmpeg/djpeg/gm）。
- **`scripts/jpeg_lite.py`**：纯 Python 基线 JPEG 解码（SOF0/SOF1、Huffman、IDCT、4:4:4/4:2:2/4:2:0
  等采样、重启间隔/标记；渐进式/算术编码会明确拒绝以便走 Pillow/外部转换器）。
- **`scripts/probe_env.py` / `read_case.py` / `inspect_image.py` / `verify_outputs.py`**：
  环境探测、输入摘要（`case_brief.json`）、单图诊断（坐标框/刻度/背景/网格/主色/标定预览/叠加图）、
  交付门禁（CSV 表头与数值、系列齐全、SVG 合法/有 text/有矢量/无位图/含轴名与系列名/契约字段、
  输出目录扩展名白名单）。
- **`reference/`**：`meta_schema.md`（字段映射与 overrides 全表）、`calibration.md`（检测与标定
  规则/诊断解读）、`output_contract.md`（四个输出的精确 schema）、`quality_checklist.md`（交付清单
  与自检覆盖）、`troubleshooting.md`（12 类症状→配方）。
- **`examples/`**：合成输入 `meta.json` 与案例 A 的真实运行输出（`data.csv`/`figure.svg`/
  `result.json`/`digitize_report.json`，非隐藏案例答案）；合成图由 `scripts/selfcheck.py` 运行时生成。

**关键判断规则**：数据一定是估读（不写成原始测量）；轴/系列以 meta 为准、图像用于定位与校验；
标定优先级与容错匹配打分如上；图例/网格/批注不入数据；竖棒顶避开误差棒；`overrides` 是一等公民
（诊断叠加图 + 报告 → 写 overrides → 重跑 → verify_outputs PASS）；无法恢复时降级但仍出
`result.json`，不编造。

**如何复用**：换案例只换 `/input`（图片 + meta + 可选 case.json）；同一套命令与门禁；新案例若
meta 不标准，按 `reference/troubleshooting.md` 写 `$W/digitize_overrides.json` 即自动生效；
`selfcheck.py` 可随时回归（含合成图生成器，可直接拿来造新样例）。

## 好效果

**实际做过的验证（本地、合成自备样例，不涉及平台隐藏案例）**：

1. **端到端自检 `scripts/selfcheck.py`：156/156 项断言 PASS**，在两个环境各跑一遍：
   Python 3.14.6（无 Pillow，走纯标准库路径）与 Python 3.12.14 + Pillow 12.3.0；
   全量耗时约 4.3 秒（13 个案例 + meta 解析变体 + 降级负例）。
2. **数值精度（恢复值 vs 已知真值）**：
   - A 线性双曲线 y∈[0,100]：系列 A 728 点、最大误差 0.115；系列 B（含振荡）728 点、最大误差 0.217；
     x 覆盖 [0,10]；两轴 `detected_ticks`（残差 0.003 / 0.049）。
   - B 对数 y∈[1,1000]：log10 最大误差 0.0080 / 0.0055；方法 `detected_ticks`；SVG 出现 `10⁰…10³`。
   - C 分组竖棒（4 类别 × 2 系列）：柱值 4.99/7.99/3.99/9.00 与 2.99/5.99/6.99/1.99（真值 5/8/4/9、3/6/7/2），
     8 个 `data-bar`，类别标签在 SVG。
   - D 框高比例 y：比例值最大误差 0.0047 / 0.0042；`height_fraction_frame`。
   - I 去边框（仅左+下轴）+ 向内刻度 + 深灰网格 + 黑实线/蓝虚线（虚线穿过左轴造成假刻度、80 刻度被
     盖住缺失）：黑线 736 点最大误差 0.306；虚线 575 点最大误差 0.365；网格行被检出；图例被排除。
   - J 散点：13 个标记全部恢复，x 误差 ≤ 0.002、y 误差 ≤ 0.091；系列组内 13 个 `<circle>`。
   - K 堆叠柱：段高 1.97/2.96/1.46 与 2.99/2.00/3.99（真值 2/3/1.5、3/2/4）；6 个 data-bar。
   - L 无刻度线 + 灰底（#f2f2f2）+ 仅 meta range：718 点最大误差 0.083；方法 `meta_range`。
   - M 透明背景 RGBA PNG（alpha=0）：与 RGB 版相同精度（0.115 / 0.217），背景估为 #ffffff。
   - E meta 变体（扁平键、tick 像素对、字典刻度、上标刻度、axes 列表、RGB 颜色、overrides）与
     G（`tick_values+tick_pixels`、`legend_bbox`、颜色 `#0000ff` 按色相匹配到图中 #1f77b4 而重绘仍用
     meta 的 #0000ff）都断言通过。
3. **SVG 真实渲染核对**：用 Chrome headless 把自检产物 `figure.svg` 渲染为 PNG，人工查看了
   线条图、分组柱、对数轴、去边框/虚线与堆叠柱五张：坐标轴范围/刻度/轴名、曲线与柱的颜色和形状、
   图例位置均与原图对应；文字为文本可编辑。
4. **图像解码**：内置 PNG 解码器与 Pillow 逐像素对比——RGB / RGBA / 半透明 RGBA（按白底合成）/
   灰度 / 灰度+α / 调色板 / 1-bit，全部 maxdiff=0（16 位灰度按高字节取值，与 Pillow 的
   16→8 裁剪语义不同，属设计选择）；透明背景 PNG 端到端走通。
5. **JPEG**：内置基线 JPEG 解码器 + 完整流水线跑案例 A 的 JPEG（quality 88）：728 / 727 点，
   y 最大误差 0.143 / 0.275（量程 100），`verify_outputs` PASS；解码器与 Pillow 对比：4:4:4
   maxdiff=3（mean 0.011），4:2:0/4:2:2 的 mean 误差 ~1.8（色度上采样实现不同：最近邻 vs 滤波）。
6. **额外 ad-hoc**：带误差棒帽的柱图真值 4.0/7.0/5.5 → 恢复 3.98/6.99/5.49（柱顶避开须线）；
   meta 的 `series` 为字符串列表 + 独立 `colors`/`types` 列表也能解析。
7. **降级**：缺图与损坏图都产出 `result.json`（`status=degraded`、`errors` 含 decode 失败）、
   仅表头的 `data.csv`、带坐标轴/轴名/图例文字的 `figure.svg`；`verify_outputs` 对全部正常案例
   PASS（30+ 项），所有输出目录只含 `.csv/.svg/.json`。

**尚未验证 / 限制**：
- **未在平台隐藏案例上运行**（隐藏输入不可见）；meta 字段布局按容错规则覆盖常见写法，完全陌生
  时需写 `digitize_overrides.json`。
- 本机没有 matplotlib，未直接用 matplotlib/seaborn 实图验证；已用合成图覆盖实线/虚线/散点/分组柱/
  堆叠柱/误差棒帽/去边框/向内刻度/网格/灰底/透明 RGBA/JPEG。
- 多系列曲线相互重叠遮挡、图例压在数据上、极细 1 px 线、渐进式 JPEG（无 Pillow 时）会降低精度
  或需要 overrides；竖棒误差棒帽极宽时可能需 `exclude_boxes`。
- `figure.svg` 的字体使用通用无衬线族、图例位置按 meta/检测重建，不保证与原绘图软件逐像素一致；
  虚线/点线默认重绘为实线（meta 未给线型时）。
- 数据是像素估读，不是原始测量记录。
