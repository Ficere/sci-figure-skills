# examples/ — 合成样例（非隐藏案例答案）

本目录只放**文本**（提交包不收二进制/图片）。合成输入图在运行时由 `scripts/selfcheck.py`
用纯标准库生成（`scripts/synthchart.py` 画抗锯齿曲线/柱/刻度/文字/图例，`scripts/imgio.py`
写 PNG），再跑真实流水线。

## example_input/

- `meta.json`：案例 A（线性双曲线 + 图内图例）的元数据：x/y 轴名、线性类型、刻度值、范围、
  两个系列（名称、颜色、类型）。
- 对应的合成图 `figure.png`（900×640）**不在包里**；运行下面的命令即可生成并复现：

```bash
python3 scripts/selfcheck.py --work /tmp/selfcheck_demo
# 生成物在 /tmp/selfcheck_demo/case_line/input/figure.png 与 output/
```

## example_output/

案例 A 的真实运行产物（由 selfcheck 生成的合成图得到，**非平台隐藏案例**）：

| 文件 | 说明 |
|---|---|
| `data.csv` | 两个系列各 728 个采样点（`series,x,y`）；A 为直线 y=12+3.5x（恢复误差 ≤0.12/100），B 为振荡曲线 y=88−4x+6sin(1.3x)（误差 ≤0.22/100） |
| `figure.svg` | 可编辑重绘：16 个 `<text>`（刻度/轴名/图例），2 条 `<path class="series-line">`；无 `<image>`/base64 |
| `result.json` | `case_id=selfcheck-line`、`status=completed`、`data_csv`/`figure_svg` 映射、`summary`、`limitations` |
| `digitize_report.json` | 坐标框（自动检测 117.25,69.25–849.75,561.75）、两轴 `detected_ticks`（残差 0.003/0.049）、图例框 [696,88,738,123]、SVG 统计、耗时 |

示例输出里的 `absolute_paths` 是本机自检工作目录的路径，仅作展示；正式运行时会是 `/app/output/...`。

## 复现示例（含叠加诊断图）

```bash
python3 scripts/selfcheck.py --work /tmp/selfcheck_demo
ls /tmp/selfcheck_demo/case_line/output/
cat /tmp/selfcheck_demo/case_line/output/result.json
```

`/tmp/selfcheck_demo/case_line/work/diagnostic_overlay.png` 是叠加诊断图（绿框/品红刻度/
橙框图例/黑十字采样点），可用来核对提取质量。
