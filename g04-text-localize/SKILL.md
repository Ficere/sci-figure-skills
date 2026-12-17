---
name: figure-text-correction-bilingual-typesetting
description: 按给定词表/校对文本修正科研图片中的错字、数字、单位与科学符号，按需把短标签改成长标签或中英双语版本，并处理换行、字号与位置以防拥挤遮挡；适用于输入含原图、正确文字或中英对照表、字体规则的场景（错字修正、标签替换、中英双语排版、text correction、bilingual labeling）。
---

# 科研图片文字修正与中英双语排版

按输入给定的文字把图内标签改**准**、改**全**、排**清楚**，同时保住其他图形和指示关系。
做法：**读词表/任务 → 在原图上精确定位每个标签 → 只在该标签框内擦除墨迹并重排新文字
（字号按旧字匹配、自动换行/缩字号、双语分行）→ 校验文字零截断、框外像素零改动**。

## 何时使用

触发示例：「把图中的 MAPs 改成 MMPs」「按 terms.json 把这些标签转成中文/中英双语」
「长标签会挤，帮我换行并调字号」「单位/上下标写错了，修正文字」。
反例：整图重排/箭头校正（G02）；局部改色/换素材/连续版本（G03）；要求自行决定科学术语
翻译或新增内容。

## 不变量

1. **文字只来自输入**：新文本逐字取自 `task.md` / `terms.json`；不自行翻译、不改写、
   不删限定语、不改单位/符号写法（μ vs µ、CO₂ vs CO2、±、×、°C）。
2. **语言版本严格按题目**：要求英文就保持英文（不能因为提示词是中文就改中文）；要求双语
   就两种语言都给；不额外生成未要求的语言版本。
3. **不截断**：长标签靠换行/缩字号/合理 bbox 解决，绝不删词或加省略号。
4. **只改文字**：bbox 之外像素与原图逐像素相同；其他图形、颜色、箭头关系、未列出的标签
   不动（`protect` 兜底）。
5. **交付真实产物**：`figure.png` + `labels_check.json` + 满足 `output_contract` 的
   `result.json`；不交建议稿、不编造检查。

## 运行契约

- 输入：`/input/case.json`、`/input/task.md`、`/input/original.png`、`/input/font_rules.json`、
  `/input/terms.json`（若有）、`/input/capability_scope.json`。
- 输出到 `/app/output/`：通常 `figure.png`、`labels_check.json`，外加 `result.json`。
- 工作目录 `/app/work`；Skill 目录 `/skills/weekly-skill`。
- `result.json` 字段用契约中的相对路径；绝对路径放 `absolute_paths`。
- 需要 Python 3 + Pillow + numpy。

## 工作流

### Step 0 — 环境

```bash
SKILL=/skills/weekly-skill; W=/app/work; O=/app/output; mkdir -p "$W" "$O"
python3 "$SKILL/scripts/probe_env.py" --work "$W"
```

### Step 1 — 读题、读词表、看原图

```bash
python3 "$SKILL/scripts/read_case.py" --input /input --work "$W"
python3 "$SKILL/scripts/inspect_image.py" --image /input/original.png --ocr --out "$W/image_report.json"
```

- 完整读 `/input/task.md`、`/input/terms.json`、`/input/font_rules.json`、
  `/input/capability_scope.json`。
- 确定**目标语言版本**（zh / en / bilingual / 按题面）、要改哪些标签、每个标签的新文本。
- 用看图能力核对原图上的旧文字与位置；有 OCR 时 `image_report.json.ocr.tokens` 给候选框，
  也可 `scripts/locate_text.py --labels "旧标签1;旧标签2"` 按名字筛框。

### Step 2 — 写 text_edits.json（逐标签一项）

按 `reference/text_edits.md` 写 `/app/work/text_edits.json`：

- `language`：目标语言版本，必填。
- `items[]`：`id`、`old`、`new`、`bbox`（原图像素框，**给足空间**，可含周围空白但不盖其他
  图形/文字）、可选 `font_size`、`align`、`line_spacing`、`background`、`text_color`、`font`。
- 双语用显式 `\n` 分行（如 `中文\nEnglish`），或按题目指定格式；长标签让引擎自动换行/缩字号。
- `protect`：明确不能动的图形区域；`verified_unchanged`：已核对无需改动的标签。
- **新文本必须逐字对照词表**：例如 `MAPs → MMPs` 不要顺手改别的；单位/符号按给定写法
  原样照抄。

### Step 3 — 合成并复核

```bash
python3 "$SKILL/scripts/apply_text_edits.py" --base /input/original.png \
  --spec "$W/text_edits.json" --out "$O/figure.png" --report "$W/text_edit_report.json" \
  --font-rules /input/font_rules.json --input /input
```

- 必须看到每条 `fit=True`，且 `outside item bboxes changed: 0`、`protected changed: 0`。
- 打开 `$O/figure.png` 逐条检查：文字内容是否准确、语言/双语是否正确、字号是否协调、
  有无重叠/越界/遮挡、中文是否方框乱码。不理想就改 `text_edits.json`（换行、bbox、字号）
  重跑——不要直接改 PNG。
- 若某条放不下：优先扩 bbox 到周围空白；其次缩小字号（不低于 `font_rules.min_font_size`）；
  再不行用显式 `\n` 合理断行；**不得删词**。

### Step 4 — 写核对结果 + 门禁

```bash
python3 "$SKILL/scripts/finalize.py" --input /input --work "$W" --output "$O"
```

- 生成 `/app/output/labels_check.json`（每条 old/new/lines/font_size/fits/verified + 语言 +
  改动像素/保护检查）与 `result.json`，并跑门禁：
  必需产物齐全、PNG 非空白、尺寸与原图一致、所有标签 fit 且渲染文本=期望文本、
  bbox 外与受保护区域零改动。
- 打印 `RESULT: PASS` 才算完成。

### Step 5 — 收尾

- `ls -l "$O"` 对照 `output_contract`；只放契约要求的产物。
- 可选：`python3 "$SKILL/scripts/selfcheck.py" --work "$W"` 用合成样例验证环境与链路。

## 排版规则（引擎内置）

- **字号**：默认向上匹配旧文字墨迹高度（×1.08），保证视觉比例不突兀；放不下时循环缩小，
  最小到 `font_rules.min_font_size`（默认 8）。
- **换行**：显式 `\n` 保留；中文按字、拉丁按词；单段多行时做**均衡换行**（避免最后一行
  只剩一两个字）；优先不拆拉丁单词。
- **擦除**：只把 bbox 内"与背景差异大"的墨迹像素换成背景色（背景默认取 bbox 内置信度
  最高的众数色），所以框线、渐变、抗锯齿图形会保留。
- **文字颜色**：默认取旧文字核心墨迹色；也可显式指定。
- **字体**：含中文用 CJK 字体、纯拉丁用拉丁字体；可由 `font_rules.json` 的字体字段指定。
- **不动区域**：bbox 之外逐像素保持原图；`protect` 区域在全部操作后从原图恢复。
- **图片尺寸不变**（与原图一致）。

## 语言版本规则

- `language` 按题面填：`zh` 中文版、`en` 英文版、`bilingual` 中英双语（或 `as_required`
  表示按输入要求、无需统一）。
- **不得**因任务提示词是中文就把要求保持英文的图稿改成中文（题面能力边界明确要求）。
- 双语排版时中文与英文分行，两行都完整；若给定对照表，按表逐字使用，不自行改译法。
- `labels_check.json` 的 `language` 与每条的 `language` 如实记录，供评审核对。

## 环境与降级

- 正常：Python 3 + Pillow + numpy。`probe_env.py` 会报告 `font_cjk`。
- 无 CJK 字体：先 `export SCI_FIG_CJK_FONT=/path/to/NotoSansCJK-Regular.ttc`（或环境里已有的
  中文 TTF/TTC）再跑；仍无则中文会变方框，必须如实说明，或改用运行时图像编辑工具
  （提示词里逐字给出每条标签的新文本与位置，并要求不写其他区域），再用 G03 的
  `replace_region` 合成——但仍要保证 bbox 外像素不变。
- 无 numpy/Pillow：无法做像素级文字替换，如实报告缺少运行时能力，不伪造图稿。

## 常见坑

- 把 "MAPs" 顺手改成 "MAPs"+"MMPs" 的混排、或把单位改成 ASCII 近似（µ→u、°→o）——
  都是文字准确性失分点，逐字照词表。
- bbox 太小：`fits=false`，或被挤成极小字号。放宽 bbox（利用周围空白）或显式 `\n`。
- bbox 太大盖住邻接图形/文字：即使字对了，也破坏"不该改的保持原样"。框只包该标签。
- 只给 `new` 不给 `old`：核对表会缺旧值，降低可核查性；尽量记录旧文字。
- 英文图被改成中文/双语：违反语言版本要求（注意 task.md 的措辞，不要跟着提示词的语言走）。
- 直接对 PNG 二次压缩/缩放：会改变未改区域像素；必须用 `apply_text_edits.py` 原尺寸输出。

## 文件分工

| 文件 | 作用 |
|---|---|
| `scripts/probe_env.py` | 探测 Pillow/numpy/字体/OCR/外部工具 |
| `scripts/read_case.py` | 校验输入哈希、汇总 JSON 与 task |
| `scripts/inspect_image.py` | 图像尺寸/背景/主色/OCR/差异 |
| `scripts/locate_text.py` | 用 OCR 按标签名找候选 bbox（没有 OCR 时如实提示） |
| `scripts/apply_text_edits.py` | 框内擦墨迹 + 重排新文字 + 像素保护硬断言 |
| `scripts/finalize.py` | `labels_check.json` + `result.json` + 门禁 |
| `scripts/selfcheck.py` | 合成样例端到端自检 |
| `scripts/figlib.py` | 字体查找、均衡换行、测量、IO 公共库 |
| `reference/*.md` | 输入契约、text_edits 说明、逐条质量清单 |

## 限制

- 需要能从图里读出旧标签位置（看图能力、OCR 或输入给出的位置）；三者都没有时只能依赖
  task.md 的文字描述，准确性下降，需在 `labels_check.json` 的 limitations 如实写明。
- 字体由运行环境决定；题面若要求特定字体族而环境没有，只能选最接近可用字体并记录。
- 只处理文字替换/双语排版；不负责改图形、改颜色、整图重排或版本管理。
