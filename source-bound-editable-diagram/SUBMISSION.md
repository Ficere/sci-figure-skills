# SUBMISSION — 科研示意图生成与编辑（source-bound-editable-diagram）

## 好任务

**面向的场景**：把来源材料（机制/流程文字描述、数据表、原图、任务要求）变成**科学上成立、能继续编辑、
每个元素可追溯**的科研示意图与数据图表——机制图/关系图/流程图/分组柱状图/折线图，交付可编辑分层
SVG + PNG/PDF 导出件 + 图例映射 + 来源记录。典型触发：「根据这段机制描述画 figure03 的示意图，抑制画
T 形」「按这个 CSV 画柱状图，图例颜色要和分类对上」「给论文/答辩稿/基金本子出可编辑图稿」「把现有示意图
按新材料改」("editable relationship schematic", "mechanism/pathway diagram", "source-bound drawing
workorder")。

**为什么值得做**：这类任务的失败高度集中在科学错误而不是"不好看"——上下游画反、抑制画成激活、包含
关系画成并列、图上冒出材料里没有的基因/浓度/时间点、图例和 CSV 对不上、只有位图改一个字就要重画、
导出不符合要求。本 Skill 把「读源→建内容模型→逐元素 quote 溯源校验→分层布局/数据驱动绘制→可编辑
SVG+PNG/PDF→交付门禁」固化成确定性流水线：科学内容只来自输入，每个实体/关系都能回到原句；图表从实际
CSV 读数值；改数据重跑即重绘且图例映射不漂移。

**明确不处理**：统计推断/显著性计算、正文写作/文献综述、海报插画/照片级重绘；不预置任何案例答案，
所有实体/关系/数据都在运行时从 `/input` 材料生成。

## 好作品

- **入口 `SKILL.md`**：frontmatter `name`/`description`（中英触发词）；不变量、运行契约、Step 0–6 可执行
  工作流（probe → read_case → extract_candidates → 写 canonical → validate → render+看图 → finalize →
  收尾自检）、schema、关系图形语法表、异常处理与边界。读取后可直接照做。
- **单一事实源 `canonical.json`**：`entities / relations(from→to) / groups / legend / charts / notes`，
  每个 entity/relation 带 `source {file, quote[, line]}`；`reference/canonical_model.md` 给全字段与状态机。
- **脚本分工**（仅 Python 3 标准库；Pillow 用于栅格预览；全部可无网络运行）：
  - `probe_env.py`：Python/Pillow/转换器/字体与渲染路线，10 秒侦察。
  - `read_case.py`：清点 `/input`（sha256/类型）、解析 `case.json` `output_contract`、任务线索（方向/格式/关键词）。
  - `extract_candidates.py`：从材料抽实体候选、关系候选（中英文 cue + 箭头记号，带 file:line 原句）、
    CSV/TSV/JSON 表清单——给 agent 一个可核对的草稿锚点。
  - `validate_canonical.py`：图完整性 + 图表列绑定 + **quote 级溯源校验**（quote 必须在文件中逐字找到，
    否则 `E_PROVENANCE_QUOTE` 硬错误）；输出 `provenance` 状态与计数。
  - `render_diagram.py`：关系图 SCC+最长路径分层、重心排序、显式 layer/order 支持、自动换行/缩字号、
    正交走廊连线（跨层/回边/同层）、箭头/T 形/双头/虚线语法、边标签避让；图表分组柱/折线/点图、nice
    ticks、SD 误差棒、数值标签、单位轴标题、系列→颜色图例；同模型输出**分层可编辑 SVG**（真实
    `<text>`、`<g id="node-...">`、`data-role` 溯源钩子、`<metadata>`、无 `<image>`）+ **PNG**（2× 超采样）
    + **PDF**（cairosvg/rsvg-convert/inkscape 矢量，缺失时 Pillow 栅格并如实标注）。
  - `finalize.py`：交付门禁——重跑校验、SVG 可编辑/实体 role/无位图、PNG 签名+非空白+尺寸、PDF 头尾、
    画布方向、边数、图表数据；写 `changes.md`/`provenance.json`/`export_report.json`/`result.json`
    （`case_id` + 全部 `output_contract` 字段，支持 `--assign`）。
  - `selfcheck.py`：合成材料的 23 项端到端自检（见下）。
- **可复用**：所有标签/关系/数据来自 `canonical.json` 与输入 CSV，无案例硬编码。`reference/` 5 篇（schema、
  关系语义、图表规则、溯源与导出、质量清单）、`templates/` 3 个、`examples/` 合成输入 + 纯文本示例输出
  （PNG/PDF 运行期生成，不进提交包）。换案例只重做 Step 1–2。
- **诚实降级**：无 Pillow → 只出 SVG 并标 partial；无矢量 PDF 转换器 → 栅格 PDF + `pdf.vector=false`；
  无 CJK 字体 → `SCI_FIG_CJK_FONT` 或记录 glyph 风险；材料是 PDF/图片 → `note_only` 溯源，不编 quote。
- **公开仓库**：`GITHUB_URL.txt` 指向 `Ficere/sci-figure-skills` 的 `source-bound-editable-diagram/` 目录
  （未登录可打开）。

## 好效果

**本地实际执行（全部用合成自备样例，不涉及平台隐藏案例）**：

```
PY=/Users/dp/.dsh/dsh-runtimes/dsh-primary-runtime/dependencies/python/bin/python3
$PY outputs/scripts/selfcheck.py --work work/selfcheck
→ RESULT: PASS (23/23 checks)
```

23 项检查覆盖：probe_env；read_case 契约键；extract_candidates 关系（5 条带原句）与表（3 行 CSV）；
canonical 校验 PASS 且 6 entities + 5 relations + 2 groups + chart 全部 `verified`（quote 逐字命中）；
render 产出 svg/png/pdf；SVG 50 个 `<text>`、`data-role="entity-label:e_il6"`、`id="node-e_il6"`、无 `<image>`；
PNG 横版 2000×1043；PDF `%PDF-1.4`；finalize PASS；`result.json` 含 `case_id` + 6 个契约字段且
`editable_source=figure.svg`、`exports=figure.svg; figure.png; figure.pdf`；`provenance.json` 14 个元素
全部 verified；**确定性**：两次渲染 SVG/PNG 字节一致；**数据更新重绘**：CSV 数值翻倍后 `layout_report` 的
`values` 由 `[[42.1,18.3,9.4],[44.5,39.6,24.8],[41.8,35.2,31.0]]` 变为
`[[84.2,36.6,18.8],[89.0,79.2,49.6],[83.6,70.4,62.0]]`，系列颜色/标签不变且图例仍全在 SVG；
**负例**：错 quote→`E_PROVENANCE_QUOTE`、未知端点→`E_REL_NODE`、缺 source→`E_PROVENANCE_MISSING`、
缺列→`E_CHART_SERIES`、删 PNG→`FINALIZE FAIL`（`E_GATE_MISSING`）；
**竖版**（portrait/TB，6 节点无图表）门禁 PASS 且高>宽；**纯图表**（entities 为空）三层校验均 PASS。

**示例运行**（`examples/synthetic_case/input` + `examples/example_output/canonical.json`）：
6 实体（IL-6/IL-6R/SOCS3/STAT3/PD-1/CD8+ T-cell exhaustion）、5 条关系（bind/activate/inhibit/promote/
leads_to）、分组柱状图（3 状态 × Control/Anti-IL-6/Anti-PD-1，带 SD 误差棒与数值标签），画布 2000×1083，
`FINALIZE PASS`，14 个元素溯源全部 `verified`；已人工打开 PNG 目视确认箭头方向（抑制为红色 T 形虚线、
跨层边绕外侧走廊、边标签不压节点/图例）。示例输出只保留文本（`figure.svg` 等），PNG/PDF 由运行时生成，
避免把二进制放进提交包。

**尚未验证 / 限制**：
- 未在平台固定隐藏案例上运行（只见 `case.json` 契约；隐藏材料不可见），未做基础 Agent 对照打分；
  本报告不含任何平台分数。
- 未在目标 Docker 镜像实跑：本地 Python 3.12.14 + Pillow 12.3.0；目标镜像若无 Pillow/PDF 转换器/CJK 字体，
  按 SKILL.md 的降级路径处理（无 Pillow 分支未在本机实跑）。
- 本机无 cairosvg/rsvg-convert/inkscape，PDF 走 Pillow 栅格回退（`pdf.vector=false`，已在 `export_report.json`
  标明）；目标镜像若提供矢量转换器则自动优先矢量。
- 自动分层是通用布局，不保证复刻原图精确坐标；需要保留原排布时依赖显式 `layer`/`order`。
- `extract_candidates` 是正则启发式，可能漏/多提；SKILL 明确要求逐条核对，canonical 的 `quote` 校验兜底
  科学内容必须来自来源。
- 关系别名/字段容错覆盖常见写法（`from/to`、`source_entity/target_entity` 等），极端自定义 schema 需按
  `reference/canonical_model.md` 手工映射。
