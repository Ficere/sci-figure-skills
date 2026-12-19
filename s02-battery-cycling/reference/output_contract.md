# 输出契约：figure.svg / result.json / cycle_metrics.csv

## 1. 输出目录

| 文件 | 必需 | 说明 |
|---|---|---|
| `figure.svg` | 是 | 双面板矢量图（公开测试必需）；可独立打开/渲染 |
| `result.json` | 是 | 统一约定；含 `case_id`、指标、逐循环数据、`output_contract` 字段（若有） |
| `cycle_metrics.csv` | 否（额外） | 逐循环数值对账表；便于外部核验 |
| `preview.png` | 否 | 内置 Pillow 近似光栅预览；**不是**交付图本体 |

`result.json` 中 `figure`/`figure_svg` 均为 `"figure.svg"`；`outputs` 列出实际生成的文件；
`absolute_paths` 给出绝对路径；`preview` 为 null 表示未生成（缺 Pillow 时正常）。

## 2. figure.svg 结构

- 根 `<svg width="W" height="H" viewBox="0 0 W H" role="img">`，`<title>` 图名，
  `<desc>` 内含一段 JSON（`case_id`、`metrics`、`units`、`missing`、`warnings`，便于审计）。
- 面板 (a)：`x = 容量（目标口径）`，`y = Voltage (V)`，标题 `(a) Charge–discharge profiles`；
  每个选中循环两条 `<path>`：charge 实线、discharge 虚线（`stroke-dasharray`），同色（按循环着色），
  `data-label="c<cycle>-charge|discharge"`、`data-cycle`、`data-phase`；下方一行颜色图例 + 
  "Solid: charge    Dashed: discharge"。
- 面板 (b)：`x = Cycle number`，左 y = 容量（目标口径），右 y = Coulombic efficiency (%)；
  三条序列：
  - `data-series="discharge_capacity"`：红色圆点 + 线（`data-cycle`/`data-value` 在每个标记上）
  - `data-series="charge_capacity"`：蓝色方点 + 线
  - `data-series="coulombic_efficiency"`：绿色三角 + 线（右轴）
  基线循环画竖向虚线并标 `baseline N`；目标循环画竖向点线并标 `target N`。
- 底部脚注：容量口径/单位、CE 分子/分母、基准循环与保持率（目标循环）、缺失循环及处理方式、
  基准容量、平均 CE。脚注数值与 `result.json.metrics` 一致。
- 缺失循环：路径在缺失处断开（`M` 新起点），不画标记；不会连接缺失值。
- 所有文字为 `<text>`（可检索/可核对），颜色/线宽用属性内联，不依赖外部 CSS/字体文件。
- 画布尺寸来自 `figure_width`（默认 1800×约 1008；横版双面板）或竖版；字体会随画布缩放。

## 3. result.json

```json
{
  "case_id": "SC-A",
  "status": "completed",
  "figure": "figure.svg",
  "figure_svg": "figure.svg",
  "metrics_csv": "cycle_metrics.csv",
  "preview": "preview.png",
  "outputs": ["figure.svg", "cycle_metrics.csv", "result.json", "preview.png"],
  "absolute_paths": {"figure": "/app/output/figure.svg", "...": "..."},
  "figure_size_px": [1600.0, 896.0],
  "layout": "horizontal",
  "config": { "...归一化配置..." },
  "units": {
    "capacity": "mAh/g", "capacity_axis_label": "Specific capacity (mAh g⁻¹)",
    "voltage": "V", "mass": "mg", "mass_mg": 2.5, "source_capacity_units": ["mAh"], "assumptions": []
  },
  "data_summary": {
    "rows": 154, "header": ["cycle","step","capacity_mAh","voltage_V","current_mA","time_s"],
    "mapped_roles": {"cycle":"cycle","step":"step","voltage":"voltage_V","current":"current_mA","time":"time_s"},
    "capacity_strategy": "generic_step",
    "capacity_columns": [{"header":"capacity_mAh","phase":"unknown","unit":"mAh"}],
    "selected_capacity_columns": {"generic":"capacity_mAh"},
    "unit_row_skipped": false,
    "step_values": ["CC_Chg","CC_DChg"],
    "phase_row_counts": {"charge":84,"discharge":70},
    "numbering": {"base": null, "offset": 0, "sequential": false, "source": null}
  },
  "metrics": {
    "n_cycles": 10, "n_complete_cycles": 8, "n_incomplete_cycles": 2,
    "cycle_min": 1, "cycle_max": 10,
    "target_cycle": 10, "target_cycle_evaluated": 10,
    "baseline_cycle": 1, "baseline_note": "configured cycle", "baseline_capacity": 470.4,
    "retention_at_target_percent": 89.1998, "capacity_at_target": 419.596,
    "ce_at_target_percent": 97.9998, "mean_ce_percent": 98.0, "first_ce_percent": 98.0,
    "mean_retention_percent": 95.05,
    "capacity_type": "discharge", "capacity_unit": "mAh/g",
    "ce_definition": "discharge/charge", "ce_numerator": "discharge", "ce_denominator": "charge",
    "missing_policy": "gap", "profile_cycles": [1, 5, 10]
  },
  "series": {
    "cycle": [1, 2, 3, "..."], "charge_capacity": [480.0, "..."],
    "discharge_capacity": [470.4, "..."], "ce_percent": [98.0, "..."],
    "retention_percent": [100.0, "..."], "capacity_used": [470.4, "..."]
  },
  "cycles": [
    {"cycle": 1, "n_rows": 14, "charge_capacity": 480.0, "discharge_capacity": 470.4,
     "charge_step_rows": 7, "discharge_step_rows": 7, "charge_mode": "cumulative",
     "discharge_mode": "cumulative", "ce_percent": 98.0, "retention_percent": 100.0,
     "capacity_used": 470.4, "missing": []}
  ],
  "profiles": [
    {"cycle": 1, "charge": [[0.0, 3.0], [80.0, 3.2], "..."], "discharge": [[0.0, 4.2], "..." ]}
  ],
  "missing": {
    "policy": "gap", "incomplete_cycles": [{"cycle": 6, "missing": ["discharge"]}],
    "missing_charge": [], "missing_discharge": [6, 8],
    "interpolated_cycles": [], "dropped_cycles": [], "held_cycles": []
  },
  "warnings": [],
  "limitations": [],
  "capacity_type": "discharge", "capacity_unit": "mAh/g", "ce_definition": "discharge/charge",
  "baseline_cycle": 1, "target_cycle": 10, "retention_percent": 89.1998,
  "output_contract": {"...": "..."}, "contract_field_map": {"...": "..."},
  "started_at": "2026-12-19T03:00:00Z", "finished_at": "2026-12-19T03:00:02Z"
}
```

- 顶层别名（`capacity_type`/`capacity_unit`/`ce_definition`/`baseline_cycle`/`target_cycle`/
  `retention_percent`）与 `metrics` 中同名字段一致，便于直接读取。
- `profiles` 的 x 已是目标容量口径；y 已换算为 V。
- 失败时：`status:"failed"`、`error`、`traceback`（尾部）、`figure:null`、`outputs:[]`，
  仍保留 `case_id` 与输入路径。

## 4. cycle_metrics.csv

表头：`cycle,charge_capacity_<unit>,discharge_capacity_<unit>,ce_percent,retention_percent,
capacity_used_<unit>,complete,missing`（`<unit>` 如 `mAh_g`、`mAh`、`mAh_cm2`）。
缺失写空字段；`complete=0` 表示缺充电或放电；`missing` 用 `|` 分隔（如 `discharge`）。

## 5. 如何独立核对

```bash
python3 - <<'PY'
import json, xml.etree.ElementTree as ET
r = json.load(open("/app/output/result.json"))
assert r["status"] == "completed"
ET.parse("/app/output/figure.svg")              # XML 合法
m = r["metrics"]; c = r["cycles"]
# 抽查：保持率 = 目标循环容量 / 基准容量 * 100
print(m["baseline_cycle"], m["baseline_capacity"], m["retention_at_target_percent"])
PY
```

1. **数值对账**：`retention_at_target_percent == capacity_at_target / baseline_capacity * 100`
   （误差 ≤ 0.01%），`ce_at_target_percent` 等于目标循环 charge/discharge 按 `ce_definition` 计算的值。
2. **序列对账**：`cycle_metrics.csv` 每行与 `result.json.cycles` 一致；`direct` 抽查
   `charge_capacity = 数据总容量 × 换算因子`。
3. **图对账**：SVG 中 `data-series="charge_capacity"` 等标记的 `data-cycle`/`data-value` 与
   `series` 一致；基线/目标竖线位置等于 `baseline_cycle`/`target_cycle`；脚注数字与 `metrics` 一致。
4. **缺失对账**：缺失循环的路径无连接、标记不存在，脚注与 `missing` 一致；插值/丢弃/前填
   策略只按配置发生。
