# SUBMISSION — 科研绘图 G04｜文字修正与中英双语排版

## 好任务

**面向的场景**：科研图片里的标签有拼写错误、单位/符号不规范，或需要把短标签换成更完整
的长标签、按确认词表生成中文版或中英双语版。典型输入：原图、目标标签及其位置/对象说明、
准确替换文字或已确认的中英对照表、字体规则；期望产出：文字准确、语言版本正确、排版清楚、
非目标图形与关系保持原样的图稿，外加标签核对结果。

**为什么值得做**：科研图里一个字母/单位错了就可能误导读者（`MAPs`→`MMPs`、`µM`→`uM`），
而长标签/双语版最容易挤成一团或盖住图形。用"逐标签定位 → 只在该框内擦墨迹并重排 →
字号按旧字匹配、自动换行/缩字号 → 校验零截断、框外零改动"的流程，可以把这件事做成
可核验、可复用的操作，而不是靠生图模型碰运气。

**明确不处理**：不自行决定科学术语翻译（翻译只来自给定词表）；不删科学限定语来缩短
文字；不因为提示词是中文就把要求英文的图稿改成中文；不处理整图重排/箭头校正（G02）、
局部改色/换素材/版本保护（G03）。

## 好作品

- **入口 `SKILL.md`**：frontmatter `name`/`description`；正文含不变量（文字只来自输入、
  语言版本严格按题、不截断、只改文字）、运行契约、Step 0–5 工作流、排版/语言规则、
  降级与常见坑。
- **文字修改清单** `text_edits.json`（`reference/text_edits.md`）：逐标签 `old/new/bbox/
  font_size/align/line_spacing/background/text_color/font`，外加 `language`、`protect`、
  `verified_unchanged`；坐标与原图同像素。
- **像素级文字引擎** `apply_text_edits.py`：
  - 只擦除 bbox 内"与背景差异大"的墨迹像素（保留框线/渐变/抗锯齿图形）；
  - 字号默认按旧文字墨迹高度匹配（避免"新标签突然巨大/过小"），放不下自动缩到 fit；
  - 汉字按字、拉丁按词换行，单段多行做**均衡换行**（避免末行只剩一两个字），显式 `\n` 保留；
  - 文本颜色默认取旧墨核心色；`font_rules.json` 可指定字体族、最小字号、行距；
  - 硬断言 bbox 外像素逐像素不变、`protect` 区域不变、尺寸不变；每条输出 `fits`、
    `rendered_text == expected_text`；任何文本不截断。
- **核对结果** `finalize.py`：生成 `labels_check.json`（每条 old/new/bbox/font_size/lines/
  fits/verified/changed_pixels、语言版本、词表条目数、改动像素与保护检查）与 `result.json`，
  门禁拦截：产物缺失、空白图、尺寸变化、文本不一致、fit 失败、框外改动。
- **自检** `selfcheck.py`：合成样例端到端验证；`locate_text.py` 可在有 OCR 时按标签名
  找候选 bbox。所有逻辑无案例硬编码。

## 好效果

**实际做过的验证**（本地、合成自备样例，不涉及平台隐藏案例）：

1. `scripts/selfcheck.py`：造一张 1400×900 的图，含 `MAPs`、`TFEE`、`Old label`、
   `Long English label` 与一段受保护图形/不应改的 `Do not touch`；按 `terms.json` 与
   `font_rules.json` 写 4 条文字修改（含两条中英双语、一条长标签自动换行）。
2. `apply_text_edits.py`：`RESULT: PASS`；4 条全部 `fits=True`、渲染文字与期望逐字一致；
   自动字号分别为 32/32/32/28 px（与旧字协调）；长标签均衡换行为
   `这是一个较长的中文` / `标签需要自动换行` 与 `A long English label that` /
   `wraps automatically`；改动 23109 px（1.83%），尺寸保持 1400×900，
   `outside item bboxes changed = 0`、`protected changed = 0`；连续两次输出 PNG sha256
   一致（确定性，`4be246353c33fc03…`）。
3. 人工目视 `figure.png`：`MAPs→MMPs`、`TFEE→转录因子增强元件 / TFEE`、
   `Old label→旧标签 / Old label`、长标签双语换行均正确；受保护椭圆与 `Do not touch`
   未改动；无重叠、无越界、无方框乱码。
4. `finalize.py`：`RESULT: PASS`；`labels_check.json` `summary.labels_verified=4`、
   `labels_fit_bbox=4`、`checks.outside_items_changed_pixels=0`；
   `result.json` 含 `case_id` 与 `figure`/`labels_check` 两字段；词表条目数被记录。
5. 语言版本逻辑经代码审查与自检覆盖：`language` 由清单给出并写入核对结果；没有强制
   把英文图改中文的逻辑（不会按提示词语言自动改语言）。

**尚未验证 / 限制**：

- 未在平台隐藏案例上运行（隐藏输入图/词表不入包），未在目标 Docker 镜像实跑；本地用
  Python 3.12 + Pillow + numpy 验证。
- 真实案例里的标签位置需要看图/OCR 或输入给定；本机无 OCR 引擎，`locate_text.py`
  的无 OCR 分支（如实提示、不猜）未在真实 OCR 环境验证。
- 特定字体族若运行时未安装，会退到可用 CJK/拉丁字体并记录，无法保证与原图字形完全一致。
- 只处理文字替换/双语排版，不改图形、颜色、箭头或整图版式。
