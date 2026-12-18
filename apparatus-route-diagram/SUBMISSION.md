# SUBMISSION — 实验装置图与技术路线图（可编辑源文件 + 导出门禁）

## 好任务

**面向的场景**：科研人员在写实验方案、组会汇报、基金申请和论文方法部分时，需要把
「装置怎么搭、步骤怎么走、物料从哪来到哪去、技术路线分几个阶段」画成一张别人能看懂
的图。输入通常是一堆材料：装置清单/装配说明、工艺步骤、技术路线文字、部分数值与表格；
要求产出**装置结构 / 步骤顺序 / 物料流向 / 技术路线**的图稿，且**同时**交付可编辑源
文件（SVG）与导出件（PNG/PDF），并保留每个元素的来源与导出检查结果。

**为什么值得做**：这类图的每个部件、每条管路、每个箭头都对应真实实验条件，错一个连接
方向、漏一个末端单元（废液瓶/收集器）、把回退阶段画成前进，读者对整套方案的理解就会
偏。通用 Agent/生图模型常见问题是「画得像却不对」：部件名对不上材料、管路凭空补齐、
箭头反向、步骤编号错位、图例与配色不一致、只给位图没有可编辑源、字体缺失导出变方块。
本 Skill 把「读材料 → 抽实体/连接 → 内容建模 → 确定性布局 → 分层 SVG/PNG/PDF →
来源可回读校验」固化成可复用流程，让结果能被逐条质疑、改一个标签就能重新导出。

**明确不处理**：不做数据拟合/统计分析；不判断实验方案本身是否科学合理（只忠实表达
输入，不替输入背书）；不做论文排版/期刊投稿格式适配；不做局部改色/改字的图像编辑。

## 好作品

- **入口 `SKILL.md`**：frontmatter 含 `name`/`description` 与中英文触发词；正文给出
  硬不变量、运行契约、Step 0–7 可复制命令、图元/线型/版面规则、异常表、环境降级、
  限制与最短落地顺序。读完即可照做。
- **单一事实源 `canonical.json`**：把散在材料里的实体、接口、连接、分区/阶段、图例、
  数据编码、来源定位收成一份可校验模型（schema 见 `reference/canonical_model.md`）。
  渲染器只读它；改图 = 改它 + 重渲染，不手改 PNG。
- **结构化中间表示**：`extract_materials.py` 从材料中抽候选节点/边/分区/数值（每条
  带 `file#Lx` 与原文摘录），产出 `extracted.json` + `canonical.draft.json`；这是
  「先结构后布图」的新增能力，不是让模型凭空写字。
- **确定性渲染 `render_diagram.py`**：
  - 分区/阶段沿流程轴排成列（landscape 左→右）或行（portrait 上→下），节点在带内
    堆叠；自动换行/缩字号不删词；
  - 正交布线：相邻分区走走廊、同分区相邻走短连接、跨多分区走低侧专用通道、回退/回流/
    自环走高侧专用通道，每条边独占 lane；箭头类型按 `kind/style`（→、⊣、双向、虚线）；
  - 图元语义化：设备=圆角框+色条+入出口圆点、物料=椭圆、输出=双线框、判定=黄框、
    阶段=虚线内框；`ports`/`value` 直接画在图元上；
  - 图例由节点/边类型+数据编码自动生成并与实际样式一致；标签避让、画布夹取；
  - 同一份绘制指令写出**分层 SVG**（`layer-zones/edges/nodes/legend/annotations`、
    `node-<id>`/`edge-<id>` 命名组、`<metadata>` 内嵌 provenance）、**PNG**（2× 高清）
    与 **PDF**（矢量优先，否则 300dpi 光栅）；SVG 矢量源始终可编辑。
- **可回读的校验 `validate_canonical.py`**：不止查 schema——按 `source` 回读源文件，
  要求 `evidence` 摘录真的出现在 cited 行（防编造）；技术路线里未标 `feedback` 的
  倒流边报错；任何环必须含 feedback/control/inhibit 边；图例必须覆盖用到的类型；
  编码键必须存在；数字与来源行交叉检查。警告/错误写入 `validation_report.json`。
- **交付门禁 `finalize.py`**：生成 `changes.md`（实体表/连接表/图例/编码/版面与导出
  参数/字体/校验/不确定性/版本）与 `result.json`；核对 SVG 可解析且节点/边组数与
  canonical 一致、含 metadata 与图层；PNG 非空白/方向一致/尺寸下限；PDF `%PDF` 头；
  契约别名的复制与字段回填。`RESULT: PASS` 才可交付。
- **可复用脚本/模板**：`probe_env.py`、`read_case.py`、`extract_materials.py`、
  `validate_canonical.py`、`render_diagram.py`、`finalize.py`、`selfcheck.py`、
  共享库 `core.py`/`figlib.py`；`reference/` 4 篇（模型、版面样式、输入输出契约、
  质量清单）；`examples/` 自带合成输入、canonical 与示意输出。无任何正式案例硬编码。
- **可靠体验**：Step 0–7 每步一条命令、可独立重跑；异常表覆盖缺 contract/命名不同、
  扫描版 PDF、材料矛盾、无分区、节点过多、无 Pillow、无 CJK 字体、无 PDF 转换器、
  校验失败、时间不够先保交付等；每步先落盘，保证中断也有可检查产物。
- **公开链接**：`GITHUB_URL.txt` 指向公开仓库目录；未登录可访问（见 REPORT 验证）。

## 好效果

**实际做过的验证**（全部本地、合成自备样例，不涉及平台隐藏案例）：

0. **契约形态覆盖**：除文件路径契约外，`selfcheck.py` 还跑了「结果字段列表」契约
   （`case_id/status/editable_source/export_artifact/content_map/compliance_checks/
   exceptions`）——`read_case.py` 识别为 result fields，`finalize.py` 生成
   `diagram.svg/png/pdf` + `content_map.json` + `compliance_checks.json` 并在
   `result.json` 回填全部字段与映射内容（实体/边/来源、检查项、exceptions）。

1. 一键 `scripts/selfcheck.py` 跑通两条链路并全部 PASS：
   - 装置图（landscape，7 节点/6 边/3 分区，含物料椭圆、设备接口、废液虚线、节点大小
     编码）：`read_case → extract → validate → render → finalize`，SVG/PNG/PDF 齐全，
     `finalize RESULT: PASS`；
   - 技术路线图（portrait，10 节点/11 边/4 阶段，含判定节点、跨阶段 `feedback` 回路）：
     同样全链路 PASS，PNG 18xx×22xx 方向一致。
2. **确定性**：同一 `canonical.json` 连续渲染两次，SVG 与 PNG 的 sha256 完全一致
   （`selfcheck.py` 内置断言）。
3. **门禁反例**（7 个均被拦住）：摘录与来源行不符、节点缺来源、图例为空、边指向不存在
   节点、编码引用未知节点、技术路线倒流边未标 feedback、环无 feedback 边。
4. **人工目视**：打开两张合成 PNG 检查——装置图的入口/出口方向、设备堆叠顺序、废液
   虚线、图例与编码说明正常；路线图的阶段顺序、判定分支、虚线回路、图例正常（早期
   版本发现 portrait 图元宽高写反、同分区连线绕远与标签压线，已修正后重验）。
5. **抽取启发式**：对合成材料运行 `extract_materials.py --write-skeleton`，能给出带
   来源的候选节点/边并生成草稿，证明从文字到结构化中间表示可运行（仍需人工确认）。

**尚未验证 / 限制**：

- 未在平台隐藏案例上运行（只见 `task.md` 与契约形态；材料内容与隐藏要求不可见）；
- 未在目标 Docker 镜像实跑：本地用 bundled Python 3.12 + Pillow 12.3；无矢量 PDF
  转换器时 PDF 为 300dpi 光栅；无 CJK 字体时按 SKILL 降级（本地字体命中 Arial
  Unicode/STHeiti）；
- 布局是通用分区+堆叠，复杂嵌套装置/超长标签仍可能需人工调分区顺序；自环/同分区
  不相邻边走外侧走廊，极端密度下可能仍需拆分区；
- 合成样例的 `examples/example_output/` 只是**示意输出**，不代表正式案例结果；没有
  任何平台分数（未提交）。
