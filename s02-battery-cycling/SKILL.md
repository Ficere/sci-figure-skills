---
name: battery-charge-discharge-cycling-plot
description: 从电池充放电测试 CSV 与 JSON 作图配置生成准确的充放电曲线与循环性能图（figure.svg）：识别充电/放电工步与有效循环，按活性物质量换算比容量，按配置计算循环编号、容量保持率（基准循环）与库仑效率（分子/分母定义），缺失数据不补造、以断点并注明；输出 result.json（含逐循环指标）。适用于电池循环性能作图、比容量换算、CE/保持率口径核对、缺失工步处理。
---

# 电池充放电与循环性能作图

把「电池测试记录 CSV + 作图配置 JSON」变成**数据与口径一致的双面板图稿**
（(a) 充放电电压–容量曲线，(b) 比容量 + 库仑效率 vs 循环号）以及可核对的
`cycle_metrics.csv` / `result.json`。核心原则：**工步、单位、口径、基准都以数据与配置为准；
缺失值不补造；图上每个数都能在结果文件里追溯。**

## 何时使用

触发示例：「根据这份电池 CSV 和配置画充放电曲线与循环性能图」「活性物质 2.5 mg，
把容量换算成 mAh/g」「保持率以第 2 圈为基准、CE 按 charge/discharge 算」「第 6 圈缺放电，
图上留断点并注明」。也用于核对已经画好的图：循环编号、基准、容量类型、CE 定义是否与配置一致。

不适用（不要用本 Skill）：从 EIS/CV 原始数据做等效电路拟合；处理仪器私有二进制格式
（本 Skill 只读 CSV/TSV）；凭空补造缺失循环的测量值；擅自改配置指定的口径；
自动识别未知材料或给出新的电化学结论。

## 不变量

1. **不补造数据**：缺失的充电/放电容量保持为缺失；默认在曲线上断线（不连线、不插值）。
   只有配置明确 `missing_policy=interpolate/hold` 才插值/前填，并在图中脚注与
   `result.json.missing` 如实记录。
2. **口径严格服从配置**：循环编号基线、保持率基准循环、采用的容量类型（充电/放电）、
   CE 的分子/分母，全部按配置；配置缺失时用默认值并在 `metrics`/`warnings` 标明默认。
3. **单位可追溯**：容量列表头单位（mAh/g、Ah/g、Ah/kg、mAh、Ah、µAh、mAh/cm²）优先；
   其次配置单位提示；最后才默认（并写 `units.assumptions`）。比容量换算依据配置的活性
   物质量与单位（mg/g/µg/kg）。
4. **真实产物**：输出 `figure.svg`（矢量，可直接打开）+ `result.json`；不得只手写结论。
5. **不伪造图/不隐藏缺失**：图上的缺口、脚注的缺失循环号、未取到目标循环的警告都必须真实。

## 运行时契约

- 输入：`/input` 下的电池测试 CSV 与作图配置 JSON（位置/文件名以 `/input/task.md` 为准）；
  可能还有含 `case_id`/`output_contract` 的 `case.json`。
- 脚本调用方式（题目约定，可原样执行）：

```bash
python3 /skills/weekly-skill/scripts/plot_cycles.py <数据.csv> <要求.json> <输出目录>
```

- 输出（第三个参数，通常 `/app/output`）：
  - `figure.svg`：双面板图稿（(a) charge–discharge profiles，(b) cycling performance）
  - `result.json`：统一约定（`case_id`、`output_contract` 字段、指标、逐循环数据、缺失/警告）
  - `cycle_metrics.csv`：逐循环 `charge_capacity / discharge_capacity / ce_percent /
    retention_percent / capacity_used / complete / missing`（额外便于核对）
  - 可选 `preview.png`：内置 Pillow 近似光栅预览（不替代 SVG）
- Skill 目录 `/skills/weekly-skill`；工作目录 `/app/work`。脚本只用 Python 标准库；
  Pillow 仅用于可选的 PNG 预览（缺失时跳过）。

## 工作流（按顺序）

### Step 0 — 侦察环境

```bash
SKILL=/skills/weekly-skill; W=/app/work; O=/app/output
mkdir -p "$W" "$O"
python3 "$SKILL/scripts/probe_env.py" --work "$W" --out "$W/env.json"
```

只需要确认 Python 可用；Pillow/光栅器缺失只影响 `preview.png`（SVG 仍交付）。

### Step 1 — 读题、定位输入

```bash
python3 "$SKILL/scripts/inspect_inputs.py" --input /input --out "$W/inputs.json"
ls -la /input
```

- **完整读 `/input/task.md`** 与配置 JSON 原文；核对活性物质量及单位、目标循环、
  保持率基准、容量类型、库仑效率定义、目标图宽，以及（若有）缺失策略、要展示的循环、
  列名映射、步映射、单位提示、循环编号规则。
- `inspect_inputs.py` 只是按关键词打分；自己核对哪个是数据 CSV、哪个是配置 JSON。
- 若 `/input/case.json` 有 `output_contract`，脚本会自动读取并写入 `result.json`。

### Step 2 — 核对配置归一化（关键，30 秒）

```bash
python3 - <<'PY'
import sys, json
sys.path.insert(0, "/skills/weekly-skill/scripts")
from spec_utils import load_json
from cycle_model import resolve_config
data = load_json("/input/<配置>.json")   # 换成实际文件名
cfg = resolve_config(data, "/input/<配置>.json")
print(json.dumps({k: cfg.get(k) for k in (
  "case_id","active_mass_value","active_mass_unit","active_mass_g","target_cycle",
  "retention_baseline","capacity_basis","capacity_counting","ce_numerator","ce_denominator",
  "target_capacity_kind_requested","data_capacity_unit_hint","figure_width_px","layout",
  "missing_policy","profile_cycles","n_profile_cycles","numbering_base","numbering_sequential",
  "columns","step_map","unmapped_keys")}, ensure_ascii=False, indent=2))
PY
```

- 若关键字段为 `null` 或落进 `unmapped_keys`（配置用了没见过的键名），把未识别字段映射成
  规范键写一份 `/app/work/config.resolved.json` 再用它运行脚本（规范键见
  `reference/config_schema.md`）。不要改坏原始配置。
- 确认 `capacity_basis` 与 `ce_numerator/denominator` 与配置一致（特别是
  `charge/discharge` 与 `discharge/charge` 方向不能反）。

### Step 3 — 生成图与指标

```bash
python3 "$SKILL/scripts/plot_cycles.py" /input/<数据>.csv /input/<配置>.json "$O"
```

脚本会：读 CSV（自动编码/分隔符）→ 识别列与单位 → 识别充电/放电工步（或按电流符号/
电压趋势推断，或每循环 charge/discharge 列）→ 逐循环容量（支持累计/增量/步间重置）→
比容量换算 → CE/保持率（按配置基准与容量类型）→ 缺失策略 → 写 `figure.svg` +
`cycle_metrics.csv` + `result.json`（可选 `preview.png`）。

打印 JSON 摘要；`rc` 恒为 0，**成败看 `result.json.status` 与 `error`**。

### Step 4 — 自检（必须）

1. 读 `$O/result.json`：
   - `status=="completed"`，`metrics` 中 `baseline_cycle`、`baseline_capacity`、
     `target_cycle`、`target_cycle_evaluated`、`retention_at_target_percent`、
     `ce_at_target_percent`、`capacity_type`、`ce_definition`、`capacity_unit` 是否符合配置；
   - `cycles` 里抽查 1–2 个循环的 `charge_capacity`/`discharge_capacity`/`ce_percent`/
     `retention_percent` 与 `cycle_metrics.csv` 对账；
   - `missing` 是否如实列出缺失/插值/丢弃的循环；`warnings` 是否有目标循环缺失、
     单位假设、基准回退等；
   - `data_summary.mapped_roles` / `capacity_strategy` 是否选中了你预期的列。
2. **看图**：能多模态就看 `$O/preview.png`（或直接用浏览器/查看器打开 `figure.svg`）。
   检查：(a) 选中循环的充电/放电曲线与电压范围；(b) 充/放电容量与 CE 曲线、右轴 CE 刻度、
   基线竖线、目标循环线、图例不遮挡关键点、底部脚注（容量口径、CE 定义、保持率、缺失循环）
   是否与 `result.json` 一致。若不能看图，用 SVG 文本/ `data-*` 属性与结果文件核对，并在
   报告如实说明未目视。
3. 常见问题按 `reference/calculation_rules.md` 的"失败/异常 → 处理"表修：
   - `status=failed` 且报 `no capacity column` → CSV 表头未识别容量列，按 `columns`
     显式映射后重跑；
   - 比容量数量级错 10/1000 倍 → 检查质量单位（mg/g/µg）、容量表头单位（mAh/Ah/µAh）；
   - 容量只取到最后一点的一小段 → 容量是"逐点增量"时在配置里设
     `capacity_counting:"incremental"`（或反向为 cumulative）；
   - CE >100% 或 <100% 与预期相反 → 检查 `ce_definition` 的分子/分母方向；
   - 保持率基准错 → 检查 `retention_baseline`（`first`/`max`/`last`/具体循环号），
     确认循环编号规则（`cycle_numbering: "1-based"` 等）。

### Step 5 — 交付

确认 `$O` 下存在 `figure.svg`、`result.json`（+ `cycle_metrics.csv`、可选 `preview.png`）。
`result.json` 含 `case_id` 与（若有）`output_contract` 每个字段。
需要给评审的说明写到 `/app/work/analysis_notes.md`（不要放进提交包）。

## 计算口径速查（详见 reference/calculation_rules.md）

| 项 | 规则 |
|---|---|
| 工步识别 | `step` 列文本（charge/chg/充电、discharge/dchg/放电、CC/CV 组合、数字编码 1/3=充、2/4=放，支持 `step_map`/`charge_steps`/`discharge_steps`）；无 step 时按当前符号（默认正=充，可配 `current_positive`）或电压趋势；或按每循环 `charge/discharge` 列 |
| 每循环容量 | 一个工步内累计容量按"分段 max-min"求和（兼容步间重置与整个循环累计）；常量/重复值视为该步总容量；`capacity_counting: incremental` 时按逐点求和；自动模式按单调性判定 |
| 比容量 | `Q [mAh] / m(g)`；数据已是 mAh/g 或 Ah/g（×1000）则直接用；Ah/kg = mAh/g；µAh→÷1000；Ah→×1000 |
| 循环编号 | 默认保留数据中的循环号；`cycle_numbering`/`cycle_number_base`/`cycle_start` 等指定基线或 `sequential` 顺序重编；`cycle_offset` 平移 |
| 目标循环 | `target_cycle`/`target_cycles`/`cycle_range` 的最大值：数据截断到该循环；缺该循环时用 ≤ 目标且最接近的有值循环并警告 |
| 容量类型 | `capacity_type`/`capacity_basis` → charge 或 discharge（默认 discharge）；用于保持率与 `capacity_used` |
| 保持率 | `Q_basis(cycle) / Q_basis(baseline) × 100%`；baseline 由 `retention_baseline` 指定（1 / "first" / "max" / "last" / 具体圈号）；基准缺失时回退最近可用并警告 |
| 库仑效率 | 按 `ce_definition` 的分子/分母：默认 Q_dis/Q_chg×100%；`charge/discharge` 则 Q_chg/Q_dis×100%；等价的 `Q_dis/Q_chg`、文字公式都支持 |
| 缺失 | 默认 `gap`（曲线断点、CE 留空）；`drop` 丢弃不完整循环；`interpolate` 线性插值；`hold` 前填；全部记录在 `missing` 并在脚注注明 |
| 充放电曲线 | `profile_cycles` 指定；或 `n_profile_cycles`；默认取最先/中间/最后 3 个有曲线循环（≤3 时全部） |
| 图宽 | `figure_width`/`figure.width`（px/inch/mm 自动换算）；默认 1800 px；横版双面板或 `layout:"vertical"` 竖排 |

## 异常与降级（任何输入都要有 result.json）

- 配置 JSON 读不了 / CSV 不存在 / 表头无容量列：`result.json` 仍写出，`status:"failed"`、
  `error` 说明原因；不生成假图。
- 没有电压列：仍生成循环性能面板；(a) 面板显示 "No charge/discharge profile data"。
- 没有 cycle 列：按充放电相变推断循环号并警告；没有 step 列：按电流符号/电压趋势推断并警告。
- Pillow 缺失：跳过 `preview.png`；SVG 仍交付。
- 列名/步映射/单位与默认不符：优先用配置的 `columns`/`step_map`/单位提示；仍不行就按
  Step 2 写规范配置后重跑。

## 输出摘要（result.json 关键字段）

`case_id`、`status`、`figure`（=figure.svg）、`figure_svg`、`metrics_csv`、`outputs`、
`absolute_paths`、`config`（归一化配置）、`units`、`data_summary`（列映射/策略/步值）、
`metrics`（n_cycles、baseline_cycle、baseline_capacity、target_cycle、target_cycle_evaluated、
retention_at_target_percent、ce_at_target_percent、mean_ce_percent、capacity_type、
capacity_unit、ce_definition…）、`series`（逐循环数组）、`cycles`（逐循环明细）、
`profiles`（每条曲线的 `[[容量, 电压], …]`）、`missing`、`warnings`。
顶层别名：`capacity_type`、`capacity_unit`、`ce_definition`、`baseline_cycle`、
`target_cycle`、`retention_percent`。

## 参考文件

- `reference/config_schema.md` — 配置字段、别名、列映射、单位与默认值
- `reference/calculation_rules.md` — 工步/容量/单位/CE/保持率/缺失的计算公式与异常处理表
- `reference/output_contract.md` — `figure.svg`/`result.json`/`cycle_metrics.csv` 结构与核对方法
- `reference/quality_checklist.md` — 交付前核对清单

## 限制

- 只读 CSV/TSV 测试记录，不解析仪器私有二进制格式。
- 无法自动识别所有未知表头/配置键：未识别的会进入 `unmapped_keys`，需按 Step 2 映射一次。
- 自动容量计数在"逐点增量且单调递增"与"累计但只有一两个点"两种极端下可能误判；
  配置里给出 `capacity_counting` 即可避免。
- 电压曲线依赖电压列；无电压列时只出循环性能面板。
- 平台隐藏案例与 rubric 无法在本地复现；本 Skill 不含任何平台分数。
