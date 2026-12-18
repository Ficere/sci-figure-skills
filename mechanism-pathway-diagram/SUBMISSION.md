# SUBMISSION — 生物机制图与通路图（实体/作用语义 + 可编辑源文件）

## 好任务

**面向的场景**：科研人员要把一段机制材料（论文结果段、图注、通路描述、组学候选）画成
一张能被逐条质疑的机制图/通路图。图里要同时说清：有哪些生物实体（基因、蛋白、复合物、
配体、细胞类型、区室），它们之间是什么相互作用（激活、抑制、磷酸化、泛素化、结合、
募集、转运、表达、降解、反馈），通路按什么方向流动、谁在膜上谁在核内，以及颜色/线宽/
节点大小编码了什么数据、证据有多强。输入是材料 + 任务/workorder；要交付**可编辑分层
SVG**、PNG/PDF 导出件、来源与修改记录、来源映射与检查结果。

**为什么值得做**：机制图不是装饰，而是一份可被质疑的机制陈述——把名词平铺成节点、
不区分激活与抑制、把跨膜受体画进胞质、把推断画成实线、图例和配色对不上、只给位图没
有源文件，都会给出错误论断。通用 Agent/生图模型「画得像却不对」，且难核验。本 Skill 把
「读材料 → 区室/实体/相互作用+证据等级结构化 → 确定性布局 → 分层 SVG/PNG/PDF →
来源回读校验」固化成可复用流程：改一个标签只需改 `canonical.json` 重渲染。

**明确不处理**：不做表达量统计/显著性检验；不做实验设计；不做论文排版/版式美化；
不画 3D 分子结构；不对输入材料的科学结论背书（只忠实表达并标出证据等级与不确定性）。

## 好作品

- **入口 `SKILL.md`**：frontmatter 含 `name`/`description` 与中英文触发词；正文给硬不变量、
  运行契约、Step 0–7 可复制命令、命名/图元/作用语义规则、异常表、环境降级、限制、
  最短落地顺序。
- **单一事实源 `canonical.json`**：区室 → 实体 → 相互作用 → 证据等级 → 图例/编码 → 来源；
  schema 与命名约定见 `reference/canonical_model.md`。渲染器与 `changes.md`、
  `content_map.json`、SVG metadata 全部由它生成。
- **结构化抽取 `extract_mechanism.py`**：从材料逐句提候选区室（胞外/膜/胞质/核/细胞器）、
  实体（基因/受体/蛋白/复合物/配体…）、相互作用（按动词映射到 11 种 kind，按「可能/推断/
  弱」标证据等级），每条带 `file#Lx` + 原文摘录，产出 `extracted.json` 与
  `canonical.draft.json`——「先结构后布图」，不靠模型凭印象画。
- **语义化图元 `render_mechanism.py`**：
  - 区室带：`portrait` 为横行带自上而下（胞外→膜→胞质→核），`landscape` 为竖列带；
    膜区室淡黄底+虚线双层；带标题；
  - 实体：**基因斜体**（SVG `font-style="italic"`，PNG 用 italic 字体）、受体粗框、
    **跨膜实体在膜区室并画 TM 短棒 + 「跨膜 TM」标记**、复合物双线框、家族虚线框、
    代谢物/细胞类型/细胞器椭圆、配体顶部色条；自动换行/缩字号不删字；
  - 相互作用：激活绿箭头、**抑制红 T 形端**、磷酸化蓝箭头+**P 圆标**、泛素化紫箭头+
    **Ub 圆标**、结合青**双向箭头**、募集、转运（跨区室）、表达/反馈紫虚线、降解灰虚线；
    **weak→虚线、inferred→点线**；每条边独占 lane 正交布线（同区室相邻直连、不相邻绕带下、
    相邻区室穿间隙、跨多区室走侧通道、自环小回环），标签按线段长度自动缩字号/避让；
  - 图例由实体类型 + 相互作用类型 + 证据等级 + 数据编码自动生成，**与图面实际样式一致**；
  - 同一绘制指令写分层 SVG（`layer-compartments/interactions/entities/legend/annotations`，
    `entity-<id>`/`interaction-<id>` 命名组，`<metadata>` 内嵌 provenance）、PNG（窄画布
    2×）、PDF（矢量优先，否则 300dpi 光栅）。
- **可回读校验 `validate_mechanism.py`**：实体/区室/作用 schema、端点与编码键存在性、
  **原文摘录回读**（改写句/编造引用直接拦）、**同名基因/蛋白标签冲突**、**跨膜实体不在
  膜区室**、`confidence` 越界、证据等级合法、`transport` 同区室警告、基因/蛋白标签用语
  警告、物种前缀提醒、图例覆盖、数字与来源行交叉检查。
- **交付门禁 `finalize.py`**：两种契约形态都支持——文件路径映射（复制别名并回填字段）
  与**结果字段列表/字段→说明**（`case_id`/`status`/`editable_source`/`export_artifact`/
  `content_map`/`compliance_checks`/`exceptions`）；生成 `changes.md`（区室/实体/作用
  表、图例/编码、版面/导出、字体含斜体、校验、不确定性、版本）、`content_map.json`、
  `compliance_checks.json`；核对 SVG 组数/图层/metadata、PNG 非空白/尺寸、PDF 头、
  layout 计数、`validation_report.ok`。`RESULT: PASS` 才交付。
- **可复用资源**：`reference/` 4 篇（canonical schema、语义/图元/配色、输入输出契约、
  质量清单）、`examples/` 合成材料+canonical+示意输出、`selfcheck.py` 端到端+11 个反例+
  确定性+landscape 渲染；公开 GitHub 目录。
- **可靠体验**：每步一条命令可独立重跑；异常表覆盖扫描版 PDF、材料只说「调控」、
  基因/蛋白同名、跨区室同一分子、跨膜定位未明说、复合物/家族成员缺失、区室缺失、节点过密、
  字体缺失、无 Pillow、无 PDF 转换器、契约字段形态、时间不够先保交付；每步先落盘。

## 好效果

**实际做过的验证**（全部本地、合成自备样例，不涉及平台隐藏案例）：

1. 一键 `scripts/selfcheck.py`：合成 **EGFR–MAPK 通路**（12 实体：配体 EGF、跨膜受体
   human EGFR、GRB2/SOS/KRAS/RAF/MEK/ERK/p-ERK/DUSP6、转录因子 ELK1、基因 MYC；4 区室；
   13 相互作用：结合/募集/激活/磷酸化/转运/表达/抑制/反馈；1 条 `inferred` 反馈、
   1 条 `moderate` 抑制；`log2FC` 节点颜色编码）全链路 PASS：
   `read_case → extract_mechanism → validate_mechanism → render_mechanism →
   finalize`。
2. **结果字段契约**：`output_contract` 为 7 个结果字段名 → `finalize` 输出
   `diagram.svg/png/pdf`、`content_map.json`、`compliance_checks.json`，`result.json`
   回填全部字段；`content_map` 含 12 实体/13 相互作用且每条有来源；`compliance_checks`
   记录 `membrane_spanning_entities=["EGFR"]`、`gene_entities_italic=["MYC"]`、
   `evidence_levels` 含 `inferred`；`status=completed`。
3. **确定性**：同 `canonical.json` 连续渲染两次，SVG 与 PNG 的 sha256 完全一致。
4. **方向/布局**：`portrait`（区室自上而下）与 `landscape`（区室左→右）均渲染成功；
   PNG 1730×1135、SVG 命名组 12/13、5 个图层、metadata 齐备；PDF 有效 1 页。
5. **门禁反例（11 个全部拦住）**：摘录与来源行不符、实体缺来源、**基因/蛋白标签冲突**、
   **跨膜实体不在膜区室**、相互作用指向不存在实体、未知 kind、空图例、未知证据等级、
   **相互作用摘录与来源行不符**、编码引用未知实体、未知 style。
6. **人工目视**：打开合成 PNG 检查——区室顺序、膜内跨膜受体与 TM 短棒、基因斜体/紫色
   框、P/Ub 标记、T 形抑制、双向结合、推断点线、图例与 log2FC 颜色映射一致；早期发现
   并修复同区室短边标签压到节点、行间距过窄、inferred 未画成点线（已重跑复验）。

**尚未验证 / 限制**：

- 未在平台隐藏案例上运行（只看 `task.md` + 公开的 `example-input.json` 契约形态）；
- 未在目标 Docker 镜像实跑：本地 bundled Python 3.12 + Pillow 12.3；无 cairosvg/
  rsvg-convert/inkscape → PDF 为 300dpi 光栅（`pdf_vector=false`，已写入 changes.md）；
- 机制图 `portrait` 仅指区室自上而下，画布可能横向（多实体行）；复杂密集图仍需人工调
  区室/实体顺序或拆图；布局不做力导向；
- 合成样例/`examples/example_output/` 仅为**示意输出**，不代表正式案例结果；未提交，
  无任何平台分数。
