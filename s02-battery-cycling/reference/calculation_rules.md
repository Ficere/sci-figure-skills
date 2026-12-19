# 计算口径与异常处理

## 1. 工步与相别识别

按优先级（每行独立判断）：

1. **显式列映射**：`columns.step` 指向的列；若无 step 列但给了 `charge_capacity`/`discharge_capacity`
   列，则一行只有其中一列有值 → 该值所属相；两列同时有值 → `both`（汇总行）。
2. **step 列**：按 `step_map`/`charge_steps`/`discharge_steps` → 关键词（先判 discharge：
   `discharge/dchg/dis_/放电`；再 charge：`charge/chg/充电`）→ Neware 风格数字（1,3=充；2,4=放）
   → rest/静置/OCV 等返回 None（不参与容量）。
3. **current 列**（无 step 相别时）：按 `current_positive`（默认正=charge）判符号。
4. **voltage 列**（仍无相别时）：按电压滑动平均的升降判充/放（上升=charge，下降=discharge）。
5. **cycle 列**：没有时按"放电→充电"相变推断新循环（并写 warning）。

`step` 缺失的行沿用同一循环内上一行的 step；`cycle` 缺失的行沿用上一行的 cycle。

## 2. 每循环容量

对每个 (cycle, phase)，把该相所有行的容量值取出（按文件顺序；若时间列整体递减则先翻转）：

- **`capacity_counting=incremental`**（配置含 `increment/per_point/differential/delta/sum/增量/积分`）：
  `total = Σ|v_i|`；逐点 x 为累加前缀（从 0 起）。
- **`auto`**（默认）：若 n=1 或值几乎恒定（range ≤ 1e-9·max|v|）→ `total = |last|`（视为每循环总量
  重复出现的汇总列）；否则看相邻差分的负跳变比例 `neg_frac`：> 0.35 → incremental，否则 cumulative。
- **`cumulative`**：把序列按显著负跳变（`diff < -max(1e-9, 0.02·range)`）切成若干段（兼容 CC+CV
  或多个同相工步容量重置）；每段取 `max-min`（单点段取 `|v|`）；`total = Σ 段容量`；
  逐点 x 为先前列的累计偏移 + 本段 `v - seg_min`。
- 汇总型 CSV（每循环一行、charge/discharge 两列）：`charge = charge_col`，`discharge = discharge_col`；
  若同一循环多行重复同一值（range≈0）取该值；若多行递增则按上述 cumulative 规则求和。

容量单位换算（以配置的目标口径 `target_kind` 为准）：

| 数据单位 | → mAh/g（specific） | → mAh（absolute） | → mAh/cm²（areal） |
|---|---|---|---|
| mAh | ×1000/m(g) | ×1 | /A(cm²) |
| Ah | ×1e6/m(g) | ×1000 | ×1000/A |
| µAh | ×1e-3/m(g) | ×1e-3 | ×1e-3/A |
| C | ×(1/3.6)/m(g) | ×(1/3.6) | ×(1/3.6)/A |
| mAh/g | ×1 | ×m(g) | ×m(g)/A |
| Ah/g | ×1000 | ×1000·m(g) | ×1000·m(g)/A |
| mAh/cm² | ×A/m(g) | ×A | ×1 |
| Ah/cm² | ×1000·A/m(g) | ×1000·A | ×1000 |

其中 m(g)=活性物质量（g），A=电极面积（cm²，仅在面容量换算时需要）。
目标口径缺省：数据本身是比容量（Ah/kg 也算）或给了质量 → **specific**；否则**absolute**；
`target_capacity_unit`/`capacity_type` 明确写 specific/areal 时按它；缺少必要质量/面积时退化到
能算的口径并写 warning。

## 3. 循环编号

- 默认：保留数据里的循环编号（0-based 数据仍从 0 开始）。
- `cycle_numbering` / `cycle_number_base` / `cycle_index_base` / `cycle_first` / `cycle_start`：
  - 数值 N 或 `"1-based"`/`"0-based"`：平移使最小循环 = N（1 或 0）；例如数据 0..4 且配置
    `"1-based"` → 1..5。
  - `sequential`/`consecutive`/`renumber`：按出现顺序从 1 连续重编。
  - `cycle_offset`：直接加偏移。
- 保持率基准与目标循环都在**编号之后**的循环号上解释（配置写 `1` 即编号 1）。

## 4. 目标循环与评估循环

- `target_cycle`（或 range/list 的 end/max）：数据只计算到该循环（超过的循环丢弃）。
- 评估保持率/CE 时优先取恰好等于 target 的循环；若该循环缺少所配置容量类型的值，
  取 ≤ target 且容量可用的最大循环，并写 warning（`target_cycle_evaluated` 记录实际循环）。
- 若 target 小于所有数据循环：使用全部可用循环并写 warning。
- 若 target 大于数据最大循环：使用最后一个有值循环并写 warning。

## 5. 库仑效率（CE）

`CE% = Q_num / Q_den × 100`，`Q_num`/`Q_den` 由 `ce_definition` 决定：

- 含 `discharge`/`放电`/`Q_dis` 且 `charge`/`充电`/`Q_chg` 都在：
  **先出现**的是分子（`discharge/charge` 与 `Q_dis/Q_chg` → Q_dis/Q_chg；`charge/discharge` →
  Q_chg/Q_dis）。
- 只有 `discharge` 或无法解析 → 默认 Q_dis/Q_chg（`ce_reason` 记录）。
- dict `{numerator, denominator}` 直接使用；bool/缺失 → 默认。
- 缺失任一分量（或分母为 0）→ 该循环 CE 为 `null`（不补造）。

## 6. 容量保持率

- `basis` = `capacity_basis`（`capacity_type` 等解析，默认 discharge）。
- `capacity_used[cycle]` = 该循环所选容量的值（目标口径，mAh/g 或 mAh 等）。
- 基准循环选择（在 ≤ target 的循环里）：
  - `retention_baseline` = 数字 → 该循环；该循环无值 → 最近的更低可用循环，否则更高的，否则第一个（写 warning）。
  - `"first"`/`"initial"`/缺省 → 第一个有值的循环。
  - `"max"`/`"highest"` → 容量最大的循环（并列取最早）。
  - `"last"`/`"final"` → 最后一个有值的循环。
- `retention[cycle] = capacity_used[cycle] / capacity_used[baseline] × 100%`。

## 7. 缺失数据策略

按 `missing_policy` 对 **逐循环充电/放电容量** 处理（在 CE/保持率计算之前）：

- `gap`（默认）：不处理；曲线断点（SVG path 用 M 断开），CE/保持率在该循环为 null；
  脚注列出缺失循环与缺失的相。
- `drop`：充电或放电任一缺失的循环 → 该循环两列容量都置 null，不画点、不参与 CE/保持率；
  `missing.dropped_cycles` 记录。
- `interpolate`：对缺失的充电/放电容量分别按循环号线性插值（只在两端都有值的区间内）；
  `missing.interpolated_cycles` 记录；插值后的值参与 CE/保持率，脚注注明"interpolated"。
- `hold`：用前一个可用值向前填充（不外推第一点之前）；`missing.held_cycles` 记录。

任何策略都**不编造原始测量点**：电压曲线不用插值；图脚注与 `result.json` 必须能区分实测与填补。

## 8. 充放电曲线选择

- `profile_cycles` 给出 → 用给定的循环（范围内且存在电压/容量曲线；缺失的写 warning）。
- 否则 `n_profile_cycles` → 在有曲线的循环中均分选取 n 个。
- 否则：有曲线的循环 ≤3 个 → 全部；否则取最先、中间、最后 3 个。
- 每个选中循环画两条线：charge 实线、discharge 虚线；x 为容量（目标口径），y 为电压（V）。
- 没有电压列：不画曲线，(a) 面板显示提示文字。

## 9. 常见问题 → 处理

| 现象 | 可能原因 | 处理 |
|---|---|---|
| `status=failed: no capacity column` | 表头没识别出容量列 | 用 `columns: {"capacity": "实际列名"}`（或 `charge_capacity`/`discharge_capacity`）后重跑 |
| 比容量差 10×/1000× | 质量单位（mg vs g）或容量单位（mAh vs µAh/Ah） | 核对 `active_mass_unit` 与表头单位；必要时加 `capacity_unit`/`voltage_unit` 提示 |
| 容量只有最后一点或一小段 | 容量列是逐点增量，被当成累计 | 配置 `capacity_counting:"incremental"`（或反过来） |
| 首圈 CE/保持率不对 | 循环编号或基准循环错 | 核对 `cycle_numbering`（1-based/0-based）与 `retention_baseline` |
| CE 与预期取反 | `ce_definition` 分子/分母反了 | 改 `ce_definition:"discharge/charge"` 或 `"charge/discharge"` |
| 图上缺失循环仍连线 | 配置了 interpolate/hold 或 drop | 改 `missing_policy:"gap"` 或接受并在脚注说明 |
| 步没有识别（容量全空） | step 文本是自定义编码 | 配 `step_map`/`charge_steps`/`discharge_steps` |
| 横竖版不合要求 | 图宽/布局 | 设 `figure_width`（px/`in`/`mm`）或 `layout:"vertical"`/`"horizontal"` |
| 曲线没有电压 | CSV 无电压列 | 属输入限制；(a) 面板留空提示，不影响循环性能图 |
