# 交付前质量核对清单

## A. 输入理解
- [ ] 完整读过 `/input/task.md` 与技术要求 JSON 原文
- [ ] 确认 `file_name`（名称 + 扩展名）、`format`、尺寸、DPI、颜色模式、压缩、字体
      （族 + 是否嵌入）、透明度、线宽、字号、文件大小上限
- [ ] `inspect_inputs.py` 的候选已人工核对；若有 `case.json`，`case_id`/`output_contract`
      已确认
- [ ] 规范化后的关键字段都不是 `null`；`unmapped_keys` 中若有实质字段，已映射后重跑

## B. 导出结果
- [ ] `<file_name>` 真实存在、非空、魔数与 `format` 一致
- [ ] 物理尺寸符合要求（±0.2 mm；PDF/EPS 页盒精确到 0.01 mm）
- [ ] DPI（TIFF 标签回读）符合要求；PDF/EPS 无意外栅格化
- [ ] 颜色模式符合要求（TIFF 实际 mode；PDF/EPS 页面色彩算子）
- [ ] 压缩符合要求（TIFF 标签）；PDF/EPS 未声称不支持的压缩算法
- [ ] 字体为要求字体（或已记录的别名/CJK 回退）；字体嵌入满足要求
- [ ] 透明度按要求处理；线宽/字号满足要求
- [ ] 文件大小 ≤ 上限
- [ ] 矢量格式保留矢量（未做整页栅格化；`raster_images` ≤ 原图位图数）

## C. 图文完整性
- [ ] `text_clipped` 通过（或已如实 fail 并说明）
- [ ] `missing_glyphs` 通过（中文/希腊字母/上下标/特殊符号实际渲染）
- [ ] 实际查看过 `preview.png`（或已说明不能看）：标题/轴标签/图例/单位/刻度完整
- [ ] 没有增删科学内容；若有 `text_rewrites` / `layout_repairs`，已记录并解释

## D. 预检真实性
- [ ] `preflight.json` 含 `checks`（每项 required/measured/pass/method）与 `all_pass`
- [ ] `measured` 来自真实文件回读 / 真实 Figure 渲染，不是抄配置
- [ ] `failed` 列出的每个失败项都有明确原因，没有把 fail 改成 pass
- [ ] 未声称未做过的验证（如"已在 Adobe Illustrator 中打开确认"）
- [ ] 位图/插值没有冒充"原生高分辨率"

## E. 交付文件
- [ ] 输出目录含 `<file_name>`、`preflight.json`、`result.json`（+ 可选 `preview.png`）
- [ ] `result.json` 含 `case_id`、`status`、导出文件名、`preflight`、`all_pass`
- [ ] 若有 `output_contract`，每个字段都已写入 `result.json`（相对路径）
- [ ] 任何异常/缺工具场景下 `result.json` 仍存在且 `status` 如实
