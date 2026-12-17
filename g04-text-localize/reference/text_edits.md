# text_edits.json（G04 文字修改清单）

`/app/work/text_edits.json`：**每个要改的标签一项**；坐标是原图像素框
`[x0, y0, x1, y1]`（右/下不含）或 `{"x","y","w","h"}`。

```json
{
  "language": "bilingual",
  "items": [
    {"id": "L1", "old": "MAPs", "new": "MMPs", "bbox": [230, 215, 370, 285]},
    {"id": "L2", "old": "TFEE", "new": "转录因子增强元件\nTFEE",
     "bbox": [560, 170, 880, 330], "line_spacing": 1.25, "align": "center"},
    {"id": "L3", "old": "Old label", "new": "旧标签\nOld label",
     "bbox": [160, 450, 440, 560]}
  ],
  "protect": [{"bbox": [900, 280, 1160, 500]}],
  "verified_unchanged": [
    {"text": "Do not touch", "language": "en", "note": "未被要求修改，保持原样"}
  ],
  "notes": "简要说明本轮改了什么",
  "limitations": "如实写限制（例如没有视觉核对）"
}
```

## 字段

| 字段 | 说明 |
|---|---|
| `language` | 必须填：`zh` / `en` / `bilingual`（或 `as_required`）。按 `task.md`/`terms.json` 的目标语言版本填；**不能因为提示词是中文就把要求英文的图改成中文**。 |
| `items[].old` | 旧标签文字（核对用，可留空如果原图没有）。 |
| `items[].new` | 新标签文字：**逐字来自 `terms.json` / `task.md` 给定文本**。要显式换行就写 `\n`；双语通常 `中文\nEnglish`（或按题目指定格式）。不得删科学限定语、不得自创缩写。 |
| `items[].bbox` | 该标签的原图区域。**要给足空间**：引擎会优先按旧字高等比例排字，放不下才缩字号/换行；若 bbox 太小会在 `text_edit_report.json` 里 `fits=false`，交付被拒。可把 bbox 扩到标签周围的空白区（不要覆盖其他图形/文字）。 |
| `items[].font_size` | 可选，显式字号（以 `font_rules.json` 为准）；不给则自动按旧墨迹高度匹配，并保证放得下。 |
| `items[].align` | `center`（默认）/`left`/`right`。 |
| `items[].line_spacing` | 可选，默认取 `font_rules.json` 的 `line_spacing` 或 1.22。 |
| `items[].background` | 可选，显式背景色；默认取 bbox 内最常见颜色（并只擦除"墨迹"像素，保留框线和渐变）。 |
| `items[].text_color` | 可选，显式文字颜色；默认取旧文字核心墨色。 |
| `items[].font` | 可选，显式字体文件路径；默认按 `font_rules.json` -> 中文/拉丁字体自动查找。 |
| `protect` | 必须保持不变的矩形（从原图恢复）。 |
| `verified_unchanged` | 已核对但无需改动的标签（写入 `labels_check.json`）。 |

## 定位 bbox 的方法

1. 看原图（用你的看图能力）：读出标签像素位置与旧文字。
2. `python3 scripts/inspect_image.py --image /input/original.png --ocr --out /app/work/image_report.json`：
   有 OCR 时给出每个词/行的 bbox；`scripts/locate_text.py --labels "..."` 可按标签名筛出候选框。
3. 输入 JSON（`task.md`/`terms.json`）若直接给了位置，直接用。
4. 都没有时：先写粗框跑 `apply_text_edits.py`，看 `text_edit_report.json` 的 `changed_bbox`
   与输出图，反复微调（每次必须保证 `outside_ops_changed_pixels = 0` 且 `fits=true`）。

## 排版规则（引擎行为）

- 字号：默认按旧文字墨迹高度匹配（不放大得夸张）；放不下则缩小到 fit，最小到
  `font_rules.min_font_size`（默认 8）。
- 换行：CJK 按字、拉丁按词；单段多行时做**均衡换行**，避免最后一行只剩两个字；显式 `\n`
  保留。新文字**不截断**：`lines` 拼起来必须等于 `new`（`finalize.py` 会校验）。
- 擦除：只在 bbox 内把"与背景差异大"的墨迹像素替换为背景色，bbox 内的框线/渐变保留。
- 合成：bbox 之外像素与原图逐像素相同（硬断言）；`protect` 区域再恢复一次。
- 字体：含中文用 CJK 字体，纯拉丁用拉丁字体（自动查找；缺 CJK 字体见 SKILL.md 降级）。

## 自检（脚本自动）

- `apply_text_edits.py`：每条 `fits=true` 且 `rendered_text == expected_text`；
  `outside_ops_changed_pixels = 0`、`protected_changed_pixels = 0`、`size_preserved = true`。
- `finalize.py`：`result.json` 与 `labels_check.json` 写出；所有标签 `verified`；
  `RESULT: PASS` 才交付。
