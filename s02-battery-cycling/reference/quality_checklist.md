# 交付前质量核对清单（S02）

## A. 输入理解
- [ ] 完整读过 `/input/task.md` 与配置 JSON 原文
- [ ] 确认活性物质量与单位、目标循环、保持率基准、容量类型、库仑效率定义、目标图宽
- [ ] 核对 CSV 表头：cycle/step/voltage/current/time/容量列（含单位）；是否第一行是单位行
- [ ] 如果有 `case.json`，确认 `case_id` 与 `output_contract` 字段
- [ ] Step 2 归一化检查：关键字段非 null；`unmapped_keys` 中的实质字段已映射后重跑

## B. 计算口径
- [ ] 充电/放电工步识别正确（抽查若干行的 step → phase；自定义 step 值已映射）
- [ ] 容量计数方式正确（累计/增量/步间重置；抽查 1 个循环的容量 = 数据累计或求和 × 换算因子）
- [ ] 比容量换算正确（质量单位 mg/g/µg 与容量单位 mAh/Ah/µAh/比容量；数量级合理）
- [ ] 循环编号符合配置（1-based/0-based/sequential/offset；基准与目标按编号后循环号）
- [ ] 目标循环：数据截断/评估循环与配置一致；目标缺失有 warning
- [ ] 容量类型（charge/discharge）与保持率基准严格按配置；基准回退有 warning
- [ ] CE 分子/分母方向正确（CE 常见 95–100% 或按配置的非标准方向）
- [ ] 缺失策略只按配置发生（默认 gap，不插值不补造）；`missing` 列表准确

## C. 图稿 figure.svg
- [ ] XML 合法（`ET.parse` 通过），渲染正常，无乱码/裁切/元素重叠
- [ ] (a) 面板：选中循环的充电/放电曲线齐全，电压轴单位 V，容量轴单位与目标口径一致
- [ ] (b) 面板：充/放电容量与 CE 两条轴刻度正确，基线与目标竖线位置正确
- [ ] 图例不遮挡关键点；脚注（口径/CE/保持率/缺失/基准容量）数字与 `metrics` 一致
- [ ] 缺失循环在曲线上断开，没有连线或假点
- [ ] 图宽/布局符合配置（横版/竖版、px/mm/in 换算）
- [ ] 实际打开过 `preview.png` 或 SVG（或如实说明未目视）

## D. 结果文件
- [ ] `figure.svg`、`result.json`（+ `cycle_metrics.csv`、可选 `preview.png`）存在且非空
- [ ] `result.json` 含 `case_id`、`status`、`figure`、`metrics`、`cycles`、`series`、
      `missing`、`warnings`、`units`、`data_summary`、`output_contract` 字段（若有）
- [ ] 顶层别名与 `metrics` 一致；`retention_at_target_percent` 公式自洽
- [ ] `cycle_metrics.csv` 与 `cycles` 一致
- [ ] 失败路径下仍有 `result.json`（`status:"failed"` + `error`），不伪造图
- [ ] 未声称未做过的验证；不编造平台分数
