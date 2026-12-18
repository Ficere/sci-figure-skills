# 图表读取规则：读得准、提得全、讲得清、交得出

## 1. 先分清对象类型（不要硬凑定量）

| 对象 | `kind` | `quantitative` | 处理 |
|---|---|---|---|
| 照片/实物图（如机械手、试样照片） | `photograph` | `false` | 写清拍的是什么、可见的尺度/部件/状态；无坐标轴就不造轴；有比例尺就提取比例尺并换算 |
| 示意图/剖视示意/流程图 | `schematic` | `false`（除非带坐标/标尺） | 描述结构、标注、箭头与编号；没有定量对象时在 `not_quantitative_reason` 说明 |
| 折线/散点/动力学曲线 | `line_plot` / `scatter` | `true` | 轴类型/刻度/单位/图例/系列/数据点/误差线 |
| 柱状/箱线/直方图 | `bar_chart` / `box_plot` / `histogram` | `true` | 分组、柱高/中位/IQR、误差线含义（SD/SEM/CI）、显著性标记 |
| 光谱/衍射 | `spectrum` | `true` | 峰位（x）、峰强（y）、基线、单位（nm/cm⁻¹/eV/a.u.）；不凭图定物质组成 |
| 显微图 | `micrograph` | 视情况 | 目标结构、比例尺像素长度→实际尺寸、视野/染色/放大倍数 |
| 多子图 Figure | `mixed` 或按主图型 | 视情况 | 每个子图分别记录（同一图片可拆成多个 `figures[]` 条目？不：一张图片一个条目，用 `features`/`series` 里带 panel 定位） |

一张图片对应 `figures[]` 中**恰好一个**条目（`source_id` = 输入相对路径，sha256 必须与文件一致）。
条目里用 `location` 标注 panel/subplot，例如 `"panel (b) x=2.5"`。

## 2. 坐标轴

每个定量轴必须有：
- `name`（`x`/`y`/`x2`/`y2` 或 `categorical` 等）；
- `label`：按图上的标题抄（含单位与量纲，不翻译）；
- `scale`：`linear` / `log` / `categorical` / `other`——**对数轴不能当线性轴**；
- `unit`：`""` 表示图上未标单位；`unit_status` 为 `stated`（图上/图注明确）或 `not_stated`；
  未标单位时在 `note` 写「轴标题为 X，未标单位」，并在 `uncertainties` 列出；**不能把没标单位
  当无量纲**；
- `tick_step`（可选）：相邻主刻度差值；有多个刻度时优先抄刻度数值。

对数轴：读数前用两个刻度标定 `p1/v1`、`p2/v2`，用 `calibrate.py --scale log`。
双轴图：分别记录 `y` 与 `y2`，并在 `location`/`legend` 写明序列对应哪条轴。

## 3. 系列、数据点、误差线

- 先读图例：颜色/线型/标记→系列名；没有图例就写 `legend: "no legend; identified by color/position"`，
  并列为不确定项（除非图注明确）。
- 数据点：`points[]` 每点 `x`/`y`（数值）+ 可选 `x_error`/`y_error` + `evidence`：
  `{method: "tick-read" | "pixel-calibrated" | "visual-estimate", location: "panel/curve/像素区域"}`。
  - 能读刻度就直接读刻度（`tick-read`）；用像素标定要写清：刻度像素 `p1/p2`、数据值 `v1/v2`、
    目标像素、换算结果（`calibrate.py` 可复算）。
  - 只估读趋势时标 `visual-estimate`，并在 `uncertainty` 写读数量级。
  - 不要编造「看起来应该有」的点；曲线能读几个关键点就列几个，并写 `trend`。
- 误差线：能判断类型（SD/SEM/CI）就写 `y_error` 数值 + `error_type`；判断不了写进
  `limitations`/`uncertainties`，不要默认是 SD。
- 显著性标记（`*`/`**`/字母）：作为 `features[]` 记录位置、符号与图注说明；不要替作者解释
  p 值大小。
- 峰位/峰强：列峰位置（带单位）、峰高（单位/相对值）、基线；无法从图确定组成时明确说明。

## 4. 表/图注/子图关联

- 子图编号（a)(b)(c)）与图注一一对应；不要把 (a) 的数值安到 (b)。
- 图注里的条件（样本量、处理组、误差线定义、比例尺）写入 `qualitative_reading` 或对应 feature，
  并标明出自图注（`evidence.location: "caption"`）。
- 图中的字形/标签不等同于实际峰形或材料性质；不凭图断定成分、机制或因果。

## 5. 不确定性与边界

- 以下内容必须进 `uncertainties` 或条目 `limitations`：未报告误差、单位缺失、图例缺失、
  像素分辨率不足、重叠曲线、过曝/过暗、图被裁剪、只有图注没有像素、双轴对应不明。
- 读不出/未报告 → `claims` 里用 `kind: "cannot_determine"` + `why_not`，或 `uncertainties`；
  **不要猜一个数补上**。
- 解析有边界：`unprovided_objects`（只在文字中有图注、没有像素的图）列进
  `unprovided_figures[]`，附 `reason`，**不能**带 `points/axes/series/values`。

## 6. 精度与单位

- 数值保留图上可读的精度（刻度到 0.1 就写 0.1 级）；像素换算值标近似（± 一个像素对应值）。
- 单位按原图/原表写（mV 不写成 V；µm 不写成 mm；% 与比例分数不混用）。
- 比例尺换算：实测像素长度 / 比例尺像素长度 × 比例尺标注长度；写清三个数。
