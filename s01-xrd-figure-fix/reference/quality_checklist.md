# 交付前质量核对清单（S01 XRD 修复）

## A. 输入理解
- [ ] 完整读过 `/input/task.md`（若有）与 `data.json` 原文
- [ ] `inspect_inputs.py` 的 truth 摘要与原文一致：样品名、颜色、峰位/hkl、PDF 卡、面板划分、x 范围/刻度
- [ ] 包内 `figure.svg`、`data.json`、`tools/svg2png.py` 都存在；`figure.png` 将被重新导出
- [ ] 若有 `case.json`，确认 `case_id` 与 `output_contract` 字段

## B. 修复正确性
- [ ] `issues.json.summary.total == len(issues)`，每条 issue 有 `type/before/after/expected/evidence/fixed`
- [ ] 峰位标签：数值与 data 峰位一致；前缀/度数符号/后缀/小数位格式保留；位置未被移动
- [ ] hkl：标签内/独立 hkl 与 data 峰 hkl 一致；data 无 hkl 时未乱改
- [ ] PDF 卡号：每张卡号与所在样品的 data 卡一致（含互换的有效卡号被纠正）
- [ ] 样品名：图例/曲线标签名称与 data 样品一致；图例顺序（正/倒序）判断正确
- [ ] 图例颜色：swatch 颜色 = 该样品 data 颜色（无 data 颜色时为该样品曲线颜色）
- [ ] 曲线颜色：只在强证据下修改；没有乱改曲线描边
- [ ] `unresolved` 已逐条人工判断；能确定的已手工修复并在 issues 中补记

## C. 保护原图
- [ ] `checks.curves_unchanged == true`；所有 `<path d>` 与原始 SVG 完全一致
- [ ] 曲线位置/坐标、坐标轴/刻度、标题、单位、说明文字未被误改
- [ ] 只改了错误文本内容与颜色属性；没有增删元素、没有重排布局
- [ ] 干净模板（无错误）运行 → 0 issues、0 unresolved，文本与曲线不变（无假阳性）

## D. 矢量 / 位图
- [ ] `figure.png` 由修复后的 `figure.svg` 经 `tools/svg2png.py` 重新导出
      （`png_reexported == true`、`png_backend == "tools/svg2png.py"` 或降级说明）
- [ ] 实际打开 `figure.png` 与 `figure.svg` 对比：修改后的文字/颜色在 PNG 中体现，
      曲线与版面一致；PNG 不是旧文件复制
- [ ] 若 `svg2png.py` 失败：已在 `warnings`/`limitations` 如实记录，未用旧 PNG 冒充

## E. 结果文件
- [ ] 输出目录有 `figure.svg`、`figure.png`、`issues.json`、`result.json`
- [ ] `result.json` 含 `case_id`、`status:"completed"`、`outputs`、`issue_count`、`fixed_count`、
      `by_type`、`curves_unchanged`、`png_reexported`、`output_contract` 字段（若有）
- [ ] `issues.json.audit` 检查计数合理（峰位标签数/卡号数/图例条目数/曲线数）
- [ ] 没有伪造未做过的检查；没有编造平台分数
