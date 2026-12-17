# SUBMISSION — 科研绘图 G02｜关系图的箭头校正与版面重排

## 好任务

**面向的场景**：论文/报告里的关系图（机制示意图、流程图、框架图）在改图时出现
「箭头接错对象、方向画反」，或需要把横版改成竖版（反之亦然）而重新排版。输入通常
包含：原图、正确的节点与关系清单（起止、方向、含义）、目标版面要求、允许修改的范围；
期望产出是**箭头与清单逐一相符、节点/标签/关系完整、版面清楚可直接使用**的修改后图稿，
外加修改说明与 `result.json`。

**为什么值得做**：这类错误在改图时高频且致命——方向画反会把"促进"读成"抑制"，
重排版又极易挤掉标签或关系。靠生图模型"看着改"既不可控也不可核验；本 Skill 把
"核对清单 → 内容建模 → 确定性重排 → 逐项校验"固化成可复用流程，让 AI 每次都能产出
可复核、可重复的图稿。

**明确不处理**：不负责发现/推断新的生物机制或科学结论（关系只来自输入）；不恢复曲线
数据（G05）；不做纯局部改色/改字（G03/G04）；不处理需要照片级保留原图细节的场景。

## 好作品

- **入口** `SKILL.md`：frontmatter 含 `name` / `description`；正文给出不变量、运行契约、
  Step 0–6 工作流、版式/箭头规则、降级方案与常见坑，读取后可直接照做。
- **单一事实源** `canonical.json`：把散落在 `relations.json` / 原图 / `task.md` 的
  节点、标签、方向、线型、版面合成一份可校验模型（schema 见 `reference/canonical_model.md`）。
- **脚本分工**（均只依赖 Python 3 + Pillow；无 Pillow 可退回 SVG+外部光栅化）：
  - `probe_env.py` 探测环境与字体；`read_case.py` 校验输入哈希并给出关系模型草稿；
  - `inspect_image.py` 看原图尺寸/方向/配色/OCR；`validate_canonical.py` 拦住坏模型；
  - `draw_relation_figure.py`：SCC 处理环 → 分层 → 重心法排序 → 自动换行/缩字号 →
    直线/走廊正交连线 → 正确箭头（→、⊣、双向、虚线）→ 边标签避让 → PNG+SVG；
  - `finalize.py`：生成 `changes.md`+`result.json` 并做交付门禁；`selfcheck.py` 合成自检。
- **可复用**：所有标签/关系/版面均从 `canonical.json` 读取，无任何案例硬编码；换案例
  只需重做 Step 1–2。`reference/quality_checklist.md` 把题面评分维度拆成可勾选项。
- **规则要点**：抑制边画 T 形头、双向画两端箭头、间接画虚线；跨层边走外侧走廊不穿节点；
  标签只换行/缩字号、绝不删词；需要保持原排布时用 `layer/order` 提示。
- **降级**：无 Pillow → SVG + rsvg/inkscape/ImageMagick/cairosvg；无 CJK 字体 → 指定
  `SCI_FIG_CJK_FONT` 或改用运行时生图工具（给出逐字清单提示词）。

## 好效果

**实际做过的验证**（全部在本地、用合成自备样例，不涉及平台隐藏案例）：

1. 运行 `scripts/selfcheck.py`：生成一份虚构的 6 节点 / 8 边机制图（含中文+英文标签、
   抑制边、虚线边、同层/跨层边），分别以 `portrait`、`landscape` 跑通
   "校验 canonical → 渲染 → finalize" 全链路。两例均 `RESULT: PASS`；
   PNG 分别为 1442×2174、1800×1080，颜色数/对比度非空白检查通过，方向断言通过。
2. **确定性**：同一输入连续渲染两次，PNG 的 sha256 完全一致（`selfcheck.py` 内置断言）。
3. **交付门禁**：`finalize.py` 校验必需产物存在非空、PNG 合法非空白、方向与
   `layout.orientation` 一致、`layout_report` 节点/边数与 canonical 一致，并写出含
   `case_id` 与 `output_contract` 全字段的 `result.json`。
4. **人工目视**：打开合成竖版 PNG 检查：节点框不重叠、箭头指向正确、长标签自动换行、
   边标签未越出画布（早期版本发现"indirect"标签越界，已加沿路径择优+画布内夹取修复）。

**尚未验证 / 限制**：

- 未在平台隐藏案例上运行（只有 `/input/case.json` 的契约公开，隐藏输入图与关系清单不可见）；
- 未在目标 Docker 运行时实跑：本地用 Python 3.12 + Pillow 测试；运行时若无 Pillow/CJK
  字体，按 SKILL.md 的降级路径处理（尚未在本机复现无 Pillow 分支的实际输出）；
- 布局为通用分层布局，不保证复刻原图精确坐标；`relations.json` 字段名未知时依赖
  `read_case.py` 的启发式草稿 + 人工对账；
- 无视觉/OCR 能力时无法核对原图上未出现在 JSON 的装饰性文字。
