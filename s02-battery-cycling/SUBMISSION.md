# SUBMISSION — 科研绘图·电池充放电与循环性能作图（S02）

## 好任务

**面向任务**：给定电池测试记录 CSV（循环/工步/容量/电压等逐点或逐循环记录）和作图配置
JSON（活性物质量及单位、目标循环、保持率基准、容量类型、库仑效率定义、目标图宽等），
生成准确的**充放电曲线 + 循环性能图（figure.svg）**并给出可核对的逐循环指标。

**典型输入**：`/input` 下的 CSV 与配置 JSON；CSV 可能使用不同列名、不同单位（mAh/g、Ah/g、
Ah/kg、mAh、Ah、µAh、mAh/cm²；V/mV；mg/g/µg）、不同容量计数方式（逐点累计、步间重置、
逐点增量、每循环汇总列）、不同工步编码（`CC_Chg`/`CC_DChg`、中文、数字 1/2/3/4）、
局部缺失（缺充电或缺放电）。

**期望产出**：`figure.svg`（(a) 充电/放电电压–容量曲线，(b) 充/放电容量与库仑效率 vs
循环号，含基线/目标循环线与口径脚注）、`result.json`（含逐循环容量、CE、保持率、
缺失/警告、配置回显与平台契约字段）、额外 `cycle_metrics.csv`。

**明确不处理**：EIS/CV 拟合、仪器私有二进制格式、自动物相/材料判定；不补造缺失测量点；
不改变配置指定的口径；不从截图恢复数据。

**为什么值得做**：电池循环数据的列名、单位与计数方式高度不统一，手工套代码常把充电/放电
阶段认错、比容量差 10/1000 倍、保持率基准或 CE 分子分母算反；把识别、换算、按配置计算与
缺失处理固化成一个可复用 Skill + 确定性脚本，能把"图上的数与标注"和原始数据逐项对齐。

## 好作品

**入口与分工**

| 文件 | 职责 |
|---|---|
| `SKILL.md` | 触发条件、不变量、运行时契约、5 步工作流、口径速查、异常降级、限制 |
| `scripts/plot_cycles.py` | 主脚本：`plot_cycles.py <数据.csv> <要求.json> <输出目录>`；建模 → 画双面板 SVG → 写 `cycle_metrics.csv`/`result.json`（含契约字段与顶层别名） |
| `scripts/cycle_model.py` | 配置归一化、CSV 列/单位识别、工步判定、逐循环容量（累计/增量/重置）、比容量换算、循环编号、目标/基准/CE、缺失策略、充放电曲线选择 |
| `scripts/svgplot.py` | 纯标准库 SVG 绘图库：坐标轴/刻度/网格/图例/右副轴/断线路径/数据属性；输出可审计的矢量 SVG |
| `scripts/render_preview.py` | Pillow 可选近似光栅预览（`preview.png`）；缺失则跳过 |
| `scripts/spec_utils.py` | 键归一化与别名/嵌套容器读取 |
| `scripts/selfcheck.py` | 合成案例全链路自检（48 项断言） |
| `scripts/probe_env.py` / `scripts/inspect_inputs.py` | 环境侦察 / 只读定位 CSV 与配置 |
| `reference/*.md` | 配置字段别名、计算公式与异常处理、输出结构、核对清单 |
| `examples/` | 合成示例配置与数据（非隐藏案例） |

**设计要点**

1. **配置驱动、容错读法**：键归一化（含中文键）→ 别名表 → 嵌套容器（`figure`、`electrode`、
   `retention`、`coulombic_efficiency`、`capacity`）；支持 `columns` 显式列映射、
   `step_map`/`charge_steps`/`discharge_steps`、单位提示、循环编号规则、缺失策略、
   展示循环列表；未识别键进 `unmapped_keys`。
2. **工步识别优先级**：显式 step 列/映射 → charge/discharge 专用列 → 电流符号（可配正方向）
   → 电压趋势 → 放电→充电相变推断循环号；rest/OCV 不参与容量。没有 cycle/step 列也能给出
   带 warning 的合理结果。
3. **容量口径**：一个工步内按显著负跳变分段（兼容 CC+CV 或步间重置），累计型 `Σ(max−min)`；
   常量/重复列视为每循环总容量；`incremental` 模式逐点求和；`auto` 按差分负跳变比例判定；
   支持每循环 `charge_capacity`/`discharge_capacity` 汇总列（含单位行跳过）。
4. **单位可追溯**：表头单位 > 配置提示 > 默认，所有假设进 `units.assumptions`；
   mg/g/µg/kg、mAh/Ah/µAh/C、mAh/g/Ah/g/Ah/kg、mAh/cm² 自动换算。
5. **指标严格按配置**：循环编号（1-based/0-based/sequential/offset）→ 目标循环截断与评估 →
   容量类型（charge/discharge）→ 保持率基准（数字/first/last/max）→ CE 分子/分母方向。
   基准或目标缺失时如实回退并写 warning，不伪造。
6. **缺失不乱补**：默认断线（不插值）；`drop`/`interpolate`/`hold` 只在配置要求时发生，
   全部写入 `missing` 与脚注；图上断点与 `data-*` 值可由外部核对。
7. **可审计图稿**：SVG 仅用基础元素；每条序列带 `data-series`，每个标记带 `data-cycle`/
   `data-value`；`<desc>` 内嵌指标 JSON；基线与目标竖线带标签；脚注与 `metrics` 数字一致。

## 好效果

以下均为本地实际运行（合成案例，非隐藏/正式案例）；系统 Python 3.14，仅标准库
（Pillow 仅用于可选预览）。命令：

```bash
python3 outputs/scripts/selfcheck.py --work work --out work/selfcheck_report.json
# → all_ok: true；48 项断言全部通过
```

| 合成案例 | 覆盖点 | 实测结果（抽查） |
|---|---|---|
| A `case_a` | 逐点累计、`CC_Chg/CC_DChg`、mg、target=10（数据 12 圈）、baseline=1、gap、指定 3 个 profile 循环 | cycle1 charge 480.0 / discharge 470.4 mAh/g、CE 98.0%；baseline 470.4；target 10 保持率 89.1998%；cap@target 419.596；缺放电圈 6、8 断线；profiles [1,5,10] 各 7 点；SVG XML 合法且含 3 条 `data-series` |
| B `case_b` | 每循环汇总 CSV、首行单位行、`columns` 显式映射、5 mg、target=5（6 圈截断）、baseline=`max`、容量类型=charge、CE=`charge/discharge`、宽 `9.5 in` | 截断到 5 圈；charge 200.0 mAh/g；baseline=cycle1/200.0；保持率 95.0%；CE@target 103.2609%；单位行已跳过；竖版 912×893.76 |
| C `case_c` | 逐点增量（`capacity_counting:"incremental"`）、µAh、mV、数字工步+`step_map`、0→1 编号、µg 质量 | 编号 1..4；charge 400.0 / discharge 360.0 mAh/g（=1000 µAh/2.5 mg 与 900 µAh/2.5 mg）；CE 90.0%；曲线首点 3.0 V、x 步长 40 mAh/g；mass 2.5 mg |
| D `case_d` | 充电/放电分列 + state、baseline=cycle 2、CE=`Q_dis/Q_chg`、2 mg | charge 500.0 mAh/g；baseline 470.25；target 3 保持率 98.9899%；CE 95.0%；profiles [1,2,3] |
| E1 `case_e1` | `missing_policy:"interpolate"` | 插值圈 [6,8]；cycle6 discharge 442.176、CE 98.0%；完整循环 10 |
| E2 `case_e2` | `missing_policy:"drop"` | 丢弃圈 [6,8]（两列容量置空）；完整循环 8 |
| F1/F2 | 无容量列 / 坏 JSON | 均写出 `result.json`：`status:"failed"` + 明确 error；`figure:null`、`outputs:[]` |
| G | 确定性 | 同一输入两次运行 `figure.svg` 字节完全相同 |

**目视验证**：打开过案例 A 的 `preview.png`：标题、两面板标题、轴标签（Specific capacity
(mAh g⁻¹) / Voltage (V) / Cycle number / Coulombic efficiency (%)）、图例、基线与目标竖线、
脚注（口径、Q_dis/Q_chg、保持率 89.2% @ cycle 10、缺失 6/8 断线）均正确；缺失循环处容量线与
CE 线均断开。

**已知限制（如实）**：自动容量计数在"逐点增量且严格单调"或"只有单点/常量列"时可能误判，
配置给出 `capacity_counting` 即可规避；无电压列时只出循环性能面板；配置字段名完全未见过时
需按 `unmapped_keys` 映射一次；`preview.png` 是 Pillow 近似渲染（虚线在预览中显示为实线，
SVG 本体保留 `stroke-dasharray`）；未在平台隐藏案例上运行，本提交不含平台分数。
