# 作图配置 JSON：规范字段与容错读法

`scripts/cycle_model.resolve_config()` 先做键归一化（小写、去分隔符、常见中文键翻译），
再按别名查找；支持嵌套（`requirements`/`electrode`/`cycling`/`figure` 等）与数组容器。
未识别的键进入 `config.unmapped_keys`，不会静默丢弃。

## 规范字段

| 规范键 | 含义 | 常见别名（示意） | 默认 / 取值 |
|---|---|---|---|
| `case_id` | 案例号 | `task_id`, `instance_id`, `sample_id` | `/input/case.json` 优先 |
| `active_mass_value` + `active_mass_unit` | 活性物质量与单位 | `active_mass`, `active_material_mass`, `electrode_mass`, `mass`（数值/`"2.5 mg"`/`{value,unit}`）；`active_mass_unit`, `mass_unit` | 单位缺失时默认 mg 并记 `mass_assumption` |
| `active_mass_mg` / `active_mass_g` | 质量的规范换算 | 由上面导出 | mg、g、µg、kg 自动换算 |
| `area_cm2` | 电极面积（面容量用，可选） | `active_area`, `electrode_area`, `area` | 无则面容量退化 |
| `target_cycle` | 目标循环（截止/评估循环） | `target_cycles`, `target_cycle_number`, `target_cycle_index`, `n_cycles`, `cycle_count`, `end_cycle`, `cycle_range`（取 end）, `target_cycles` 列表（取 max） | 缺省 = 数据最大循环 |
| `plot_start_cycle` | 目标范围起点（可选） | `cycle_range`/`target_cycle_range` 的 start | 缺省 = 数据最小循环 |
| `retention_baseline` | 保持率基准循环 | `retention_base*`, `baseline_cycle`, `reference_cycle`, `retention_reference*`, `capacity_retention_baseline` | `1`/`"first"`/`"last"`/`"max"`/具体圈号；缺省 `first` |
| `capacity_basis` | 保持率/主指标采用的容量类型 | `capacity_type`, `capacity_basis`, `cycling_capacity`, `capacity_for_retention`, `retention_capacity*` | `charge`/`discharge`；缺省 `discharge` |
| `ce_numerator` / `ce_denominator` | 库仑效率分子/分母 | `ce_definition`, `coulombic_efficiency_definition`, `ce_formula`, `ce_calculation`, `coulombic_efficiency`（字符串/dict） | 缺省 `discharge`/`charge`（Q_dis/Q_chg） |
| `data_capacity_unit_hint` | 容量列单位提示（表头无单位时用） | `capacity_unit`, `data_capacity_unit`, `capacity_column_unit`, `source_capacity_unit` | mAh / Ah / uAh / mAh/g / Ah/g / mAh/cm2 |
| `target_capacity_kind_requested` | 目标容量口径 | `target_capacity_unit`, `capacity_target_unit`, `output_capacity_unit`, `plot_capacity_unit`, `y_unit`, `y_axis_unit`；或 `capacity_type` 含 specific/areal | `specific`（mAh/g）/`absolute`（mAh）/`areal`（mAh/cm²）；缺省：数据是比容量或给质量 → specific，否则 absolute |
| `capacity_counting` | 容量计数方式 | `capacity_counting`, `capacity_accounting`, `capacity_mode`, `capacity_definition`, `count_mode`, `capacity_increment_mode` | `auto`（按单调性）/`cumulative`（分段 max-min）/`incremental`（逐点求和）；含 `increment/per_point/delta/sum/增量/积分` → incremental；含 `cumul/step/累计/总` → cumulative |
| `missing_policy` | 缺失处理 | `missing_policy`, `missing_data`, `handle_missing`, `missing_strategy`, `gap_policy`, `interpolation` | `gap`（默认）/`drop`/`interpolate`/`hold` |
| `profile_cycles` | 充放电曲线展示哪些循环 | `profile_cycles`, `show_cycles`, `selected_cycles`, `charge_discharge_cycles`, `curves_cycles`, `cycles_to_show`, `representative_cycles` | 缺省取最先/中间/最后 3 个有曲线循环 |
| `n_profile_cycles` | 展示曲线条数（均分选取） | `n_profile_cycles`, `num_profile_cycles`, `profile_count`, `n_curves` | 有 `profile_cycles` 时不生效 |
| `figure.width` / `figure_height_px` | 目标图宽/高 | `figure_width`, `figure_width_px`, `figure_width_in`, `figure_width_mm`, `image_width`, `plot_width`；`figure:{width,height,unit}` | 宽默认 1800 px；裸数字 ≤30 视为 inch，否则 px；`mm/cm/in` 自动换算 |
| `layout` | 双面板排布 | `layout`, `orientation`, `figure_layout`, `figure_layout`, `panel_layout`, `arrangement` | 横版（宽≥1150）/竖版；`vertical/stack/1col` 强制竖排 |
| `columns` | CSV 列名显式映射 | `columns`, `column_map`, `column_mapping`, `mapping`, `field_map`, `csv_columns` | 键：`cycle`, `step`, `capacity`, `charge_capacity`, `discharge_capacity`, `voltage`, `current`, `time` |
| `step_map` | 工步值→充电/放电 | `step_map`, `step_mapping`, `state_map`, `mode_map`；或 `charge_steps`/`discharge_steps` 列表 | 如 `{"1":"charge","2":"discharge"}` |
| `current_positive` | 电流正方向含义 | `current_sign_convention`, `current_sign`, `positive_current`, `current_direction` | 默认正=charge；含 discharge 则为正=discharge |
| `cycle_numbering` | 循环编号规则 | `cycle_numbering`, `cycle_number_base`, `cycle_index_base`, `cycle_base`, `first_cycle_number`, `cycle_start`, `numbering`, `renumber_cycles`, `cycle_offset` | 缺省保留数据编号；`"1-based"`/`"0-based"` 平移使最小循环=1/0；`sequential` 顺序重编；`cycle_offset` 平移 |
| `title` | 图标题 | `title`, `figure_title`, `plot_title` | 默认 "Battery charge–discharge and cycling performance" |

## 列名自动识别（无 `columns` 时）

- **cycle**：表头含 `cycle`/`循环`/`圈`（且不含 capacity/容量）。
- **step**：含 `step`/`工步`/`charge_discharge`/`charge/discharge`/`state`/`状态`/`mode`/`process` 等（且不是容量列）。
- **voltage**：`voltage`/`电压`/`potential`/`电位` 或 `v`/`volt`/`e`。
- **current**：`current`/`电流` 或 `i`/`amp`/`a`。
- **time**：`time`/`时间` 或 `t`/`sec`/`s`。
- **容量列**：含 `capacity`/`容量` 或 `cap`/`q`；再按表头判定 `charge`/`discharge`/generic 与单位：
  - 充电：`charge`/`充电`/`chg`/`q_chg`；放电：`discharge`/`放电`/`dchg`/`q_dis`（先判放电，避免 discharge 里的 charge）。
  - 单位：`mAh/g`、`mAh g-1`/`Ah/kg`（= mAh/g）、`Ah/g`、`mAh/cm2`、`mAh`、`Ah`、`µAh`（uAh）、`C`；
    表头含 `specific`/`比容量` 但没写单位 → 视为 mAh/g；完全没有单位 → 配置提示，否则 `mAh`（specific 列 `mAh/g`）。
  - 第一数据行若是单位行（如 `,mAh,mAh` 或 `,V`）会被识别并跳过，同时更新单位。

## 单位换算

- 质量→g：mg ×1e-3，µg ×1e-6，kg ×1e3，g ×1。
- 绝对容量→mAh：Ah ×1000，µAh ×1e-3，C ÷3.6。
- 比容量→mAh/g：mAh/g ×1，Ah/g ×1000，Ah/kg ×1。
- 电压：mV ÷1000，kV ×1000（表头或 `voltage_unit`）。
- 目标口径换算因子见 `cycle_model._unit_factor_to_mAh_per_target`。

## 配置里没识别到字段怎么办

1. 跑 SKILL.md Step 2 的归一化检查，看哪些字段为 `null` / 在 `unmapped_keys`。
2. 在 `/app/work/config.resolved.json` 写规范键版本（保留原配置不动），例如：

```json
{ "case_id": "S02-C01", "active_mass": 2.5, "active_mass_unit": "mg",
  "target_cycle": 100, "retention_baseline": 1, "capacity_type": "discharge",
  "ce_definition": "discharge/charge", "missing_policy": "gap",
  "figure_width": 1800, "profile_cycles": [1, 50, 100] }
```

3. 用这份文件重跑 `plot_cycles.py`；在报告中写明原字段→规范键的映射，不伪造数据。
