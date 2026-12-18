# 科研图表解析报告 — SYN-C01

> 由 `research-figure-reading` Skill 生成；每个数值/结论附图片来源、表 id、面板/轴定位与读取方式。未给像素的图只列缺口，不构造点/轴/误差线。示例输出不代表任何正式案例答案。

## 0. 结论摘要

- 运行状态：`answered`
- 图片 1 张（要求 1），字面表 2 个（要求 2），结论 5 条（直接可读 3、推断 1、无法确定 1），未给对象 1 个
- 实际材料领域：增材制造：合成应力-应变图与力学性能表（示例）

## 1. 必做对象覆盖

### 1.1 实物图片清单

| 要求文件 | 存在 | sha256 复核 | 已解析 | 图型 | 定量 |
|---|---|---|---|---|---|
| `artifacts/SYN-fig1.png` | ✓ | ✓ | ✓ | line_plot | True |

### 1.2 原表清单

| 要求表 id | 材料中 | 已解析 | 行数 | 列数 |
|---|---|---|---:|---:|
| `SYN-P001` | ✓ | ✓ | 3 | 3 |
| `SYN-P002` | ✓ | ✓ | 3 | 2 |

## 2. 图片解析

### 2.1 Figure 1 (synthetic stress-strain plot) — `artifacts/SYN-fig1.png`

- 图型：line_plot（折线图） · 定量：是 · 置信度：`medium`
- 文件 sha256：`2e9dcb841eb1715d8c9fe357e15720d74ac32b19a96302d1ef0eaf7e76beada1`
- 坐标轴：
  - `x`：Strain (%)；scale=linear；单位=%（stated）；刻度步长=2
  - `y`：Stress (MPa)；scale=linear；单位=MPa（stated）；刻度步长=2
- 系列/数据点：
  - **synthetic curve**（图例：single solid blue line (no legend box in image)）
    - x=2，y=2（pixel-calibrated；panel (a) pixel (92,164) ~ tick 2,2）
    - x=5，y=5（pixel-calibrated；panel (a) pixel (170,110) ~ tick 5,5）
    - x=8，y=8（pixel-calibrated；panel (a) pixel (248,56) ~ tick 8,8）
- 可读特征：
  - curve endpoints：(0,0) to (10,10)（panel (a) axes corners）
- 定性解读：A single solid line rises linearly from (0,0) to (10,10); tick spacing is uniform on both axes; no error bars or annotations are visible.
- 读取依据：
  - panel (a) plot area：three points read against tick marks; axes endpoints at pixel (40,200) and (300,20)
- 限制：
  - no error bars visible
  - pixel reading approximate (+/-0.2 units)

## 3. 原表（字面保留）

### 3.1 `SYN-P001` — Table 1. Mechanical properties of specimens

| Specimen | Tensile strength (MPa) | Elongation (%) |
|---|---|---|
| PLA | 45.2 | 3.1 |
| ABS | 32.7 | 8.4 |
| PETG | 50.1 | 4.2 |

- 单位：MPa; %
- 备注：copied verbatim from material.json

### 3.2 `SYN-P002` — Table 2. Surface roughness

| Specimen | Ra (um) |
|---|---|
| PLA | 1.20 |
| ABS | 2.35 |
| PETG | 1.75 |

- 单位：um
- 备注：copied verbatim from material.json

## 4. 关键结论与证据

| 结论 | 类型 | 来源 | 定位 | 读取方式 | 依据 |
|---|---|---|---|---|---|
| Table 1 reports PLA tensile strength 45.2 MPa. | 图中/表中直接可读 | `SYN-P001` | row 1, column 'Tensile strength (MPa)' | table_literal | 45.2 |
| The plotted line passes through stress 5 MPa at strain 5% (synthetic). | 图中/表中直接可读 | `artifacts/SYN-fig1.png` | panel (a) x tick 5, y tick 5 | pixel_calibrated | line crosses the grid position x=170 px, y=110 px |
| The plotted stress increases monotonically with strain in the synthetic figure. | 合理推断 | `artifacts/SYN-fig1.png` | panel (a) full curve | inferred | three read points (2,2), (5,5), (8,8) lie on a straight line and the line has no visible reversal |
| Uncertainty/error bars of the plotted curve cannot be determined from the image. | 无法确定 | `artifacts/SYN-fig1.png` | panel (a) plot area | cannot_determine | no error bars, replicates or uncertainty band are drawn in the supplied image |
| ABS has the largest elongation (8.4%) in Table 1. | 图中/表中直接可读 | `SYN-P001` | rows 1-3, column 'Elongation (%)' | table_literal | 8.4 |

## 5. 未提供像素/材料的对象（缺口，不构造）

- Figure 2：caption only in material text; no image supplied in the package

## 6. 不确定性与限制

- Figure 1 has no error bars; pixel readings are approximate (+/-0.2 units)
- Figure 2 is caption-only in the package; no pixels supplied

## 7. 运行记录

- 流程：probe_env → discover_input → tables → figure_tools/calibrate 读数 → Agent 写 reading.json → validate_result → build_result。
- 像素校准时记录刻度像素与数值（`calibrate.py`），数值标为近似；无法读出时写 `cannot_determine`。
- 产物：`reading_report.md`、`figures.json`、`tables.json`、`claims.json`、`evidence.json`、`run_notes.md`、`result.json`。

