# 质量清单（G02）— 逐条对照题面评分维度

交付前把每条都打勾；任何一条不确定，就修完再交。

## A. 连线和箭头方向是否正确（对应评分点 1）

- [ ] 逐条对照 `relations.json`：`source → target` 与方向完全一致（不反向、不接错端点）。
- [ ] 用了正确的线型语义：抑制/阻断 → `inhibit`（⊣）；双向/互作 → `both`；间接/虚线 → `dashed`。
- [ ] `layout_report.json` 的 `edges[]` 数量 = `relations.json` 关系数；每条 `source/target/style`
      与 canonical 一致（`finalize.py` 已复核计数）。
- [ ] 没有臆造输入里不存在的关系；没有把「A→B」画成「B→A」。
- [ ] 有边标签的，标签文字与输入含义一致，且没有遮住其他边的关键部分。

## B. 节点、标签和连线是否清楚（对应评分点 2）

- [ ] 渲染后实际打开 `figure.png`（或 SVG）看一眼：节点框不重叠，边不穿过节点文字，
      边标签不压节点，文字没有被裁切/溢出。
- [ ] 长标签已自动换行或缩小字号，而不是被截断；标题/图注不挤占节点区。
- [ ] 画布分辨率足够（短边 ≥ 1200 px，默认长边约 2400 px），字体清晰。
- [ ] 颜色有区分度但不刺眼；白底、深色文字，适合论文插图。

## C. 内容是否完整、版面是否符合要求（对应评分点 3）

- [ ] `relations.json` 的每个节点 id 都在 `nodes[]` 里，标签逐字保留。
- [ ] `task.md` / `capability_scope.json` 要求的版面方向已落实：
      `portrait` 输出高度 > 宽度；`landscape` 输出宽度 > 高度（`finalize.py` 已断言）。
- [ ] 没有为了排版删除节点、标签、关系；没有擅自补学科结论。
- [ ] 要求保持原排布时，已用 `layer` / `order` 提示 + `use_hints=true` 保持相对位置。
- [ ] 输入中「不得改动」的内容完整保留；图题、注释若有则保留。

## D. 修改后的图稿是否可直接使用（对应评分点 4）

- [ ] `/app/output/figure.png` 存在、是合法 PNG、非空白（颜色数与对比度检查通过）。
- [ ] `/app/output/changes.md` 说明了做了哪些修改（摘要 / 版面 / 节点 / 关系 / 自检 / 限制）。
- [ ] `/app/output/result.json` 含 `case_id` 与 `output_contract` 全部字段，且指向的文件都存在。
- [ ] 重跑 `draw_relation_figure.py` 得到字节一致的 PNG（确定性；同一环境）。
- [ ] 没有把 PNG/PDF 等二进制放进 Skill 提交包（仅运行产物可以有二进制）。

## 常用自检命令

```bash
python3 /skills/weekly-skill/scripts/validate_canonical.py --canonical /app/work/canonical.json
python3 /skills/weekly-skill/scripts/draw_relation_figure.py \
  --canonical /app/work/canonical.json --out-png /app/output/figure.png \
  --out-svg /app/work/figure.svg --report /app/work/layout_report.json
python3 /skills/weekly-skill/scripts/finalize.py --input /input --work /app/work --output /app/output
```

`finalize.py` 打印 `RESULT: PASS` 才算交付；出现 `FAIL:` 按提示修复后重跑。
