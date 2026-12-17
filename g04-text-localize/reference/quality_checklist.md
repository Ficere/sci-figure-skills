# 质量清单（G04）— 逐条对照题面评分维度

## A. 文字、数字和符号是否准确（评分点 1）

- [ ] 每条 `new` 逐字来自 `terms.json` / `task.md` 给定文本：拼写、大小写、空格、连字符、
      希腊字母（μ/µ、α/β）、上下标、单位（°C、mmol/L、×、CO₂）与原给定写法一致。
- [ ] 没有为了排版删掉科学限定语（如 "putative"、"in vitro"、"n = 3"、误差、单位）。
- [ ] 没有把 `terms.json` 里不存在的术语自行翻译/改写；`terms.json` 有的按词表原样用。
- [ ] `labels_check.json` 中每条 `text_matches_expected = true`（渲染文字 = 期望文字，不截断）。

## B. 语言版本是否符合要求（评分点 2）

- [ ] `text_edits.json.language` 按 `task.md` / `terms.json` 的目标版本填写：
      `zh` / `en` / `bilingual`（或 `as_required`）。
- [ ] 要求英文的图稿不要因为提示词是中文就改成中文；要求双语的每处标签确实同时含
      中文与英文（或题目规定的双语格式）；要求“无需额外语言版本”时不要多生成。
- [ ] `labels_check.json.language` 与 `items[].language` 如实记录。

## C. 文字排版是否清楚易读（评分点 3）

- [ ] 每条 `fits_bbox = true`（无溢出、无重叠、无遮挡关键图形）。
- [ ] 字号与旧文字协调（默认按旧墨迹高度匹配，不明显过大/过小）；必要时按 `font_rules.json`
      的 `font_size`/`min_font_size`。
- [ ] 长标签已换行（`lines` 合理，均衡换行，最后一行不只剩 1–2 个字）；显式 `\n` 生效。
- [ ] 文字居中/对齐按原位置；双语行距（`line_spacing`）协调；对比度足够（深字浅底）。
- [ ] 实际打开 `figure.png` 检查：中文无方框/乱码、无重叠、无越界、无遮挡。

## D. 不该改的图形和关系是否保持原样（评分点 4）

- [ ] `text_edit_report.json`：`outside_ops_changed_pixels == 0`（bbox 外逐像素不变）。
- [ ] `protected_changed_pixels == 0`；`size_preserved == true`（尺寸不变）。
- [ ] 图形结构、颜色、箭头/指示关系、其他标签（`verified_unchanged`）保持原样；
      bbox 只框住该文字，不覆盖相邻图形。
- [ ] `finalize.py` 输出 `RESULT: PASS`；`labels_check.json` 与 `result.json` 齐全。

## 命令

```bash
python3 /skills/weekly-skill/scripts/read_case.py --input /input --work /app/work
python3 /skills/weekly-skill/scripts/inspect_image.py --image /input/original.png --ocr --out /app/work/image_report.json
# 写 /app/work/text_edits.json（结构见 reference/text_edits.md）
python3 /skills/weekly-skill/scripts/apply_text_edits.py --base /input/original.png \
  --spec /app/work/text_edits.json --out /app/output/figure.png \
  --report /app/work/text_edit_report.json --font-rules /input/font_rules.json --input /input
python3 /skills/weekly-skill/scripts/finalize.py --input /input --work /app/work --output /app/output
```
