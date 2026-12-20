# example_output/ — 合成案例 A 的实际运行输出

这 4 个文件由 `python3 scripts/selfcheck.py` 对合成图（两系列线性曲线 + 图内图例）真实运行
`digitize.py` 得到，**不是**平台隐藏案例的预置答案；仅用于展示输出格式与质量。

- `data.csv`：728 行/系列；真值 A: y=12+3.5x（最大误差 0.115，量程 100），B: y=88−4x+6sin(1.3x)
  （最大误差 0.217）。
- `figure.svg`：`<text>` 16 个、曲线 `<path>` 2 条、无嵌入位图（`raster_embedded=false`）。
- `result.json`：`case_id=selfcheck-line`、`status=completed`、`data_csv="data.csv"`、
  `figure_svg="figure.svg"`。
- `digitize_report.json`：坐标框/标定/图例框/warnings/limitations。

复现：`python3 scripts/selfcheck.py --work /tmp/selfcheck_demo`（见 `examples/README.md`）。
注：`result.json.absolute_paths` 指向本机自检目录，正式运行会是 `/app/output/...`。
