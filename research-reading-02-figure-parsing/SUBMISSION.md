# SUBMISSION — 科研阅读 02｜科研图表解析：读得准、提得全、讲得清、交得出

## 好任务

**真实问题**：论文图不是「一张配图」，而是数据和方法的载体。科研人员要从照片、示意图、
折线/散点/柱状/箱线/光谱/显微图里读出：轴是对数还是线性、刻度起点与间隔、单位和量级、
图例对应哪个系列、数据点/误差线/峰位/比例尺/显著性标记在哪里，还要和字面表格、图注、正文
对齐。通用 AI 读图常见三类失败：把 mV 当 V、把对数轴当线性轴；凭「看起来」补出图上没有的
点或误差线；只给一段像总结的文字，无法回查数值位置。对于只提供图注、没有给像素的图，
还会忍不住构造数据。

**为什么值得做**：图表解析要真正可用，必须能「回放」——每个数值标明面板、刻度/像素区域与
读取方式（直接读刻度 / 像素标定 / 目测）；照片与示意图不硬凑定量；读不出的量明确写
`cannot_determine`；字面表逐格保留、不改表。本 Skill 把这套纪律固化成流程与校验门禁，并
附带纯标准库的 PNG 解码、裁剪放大、行列扫描、ln/log 坐标标定工具，文本环境也能做像素级核对。

**边界**：不凭图判断物质组成/机制/因果，不替作者重算统计显著性，不构造原论文未提供的图；
不做语言润色或综述；输出只收文本，裁剪图留在 work。

## 好作品

**入口**：`SKILL.md`（合法 `name`/`description` frontmatter；触发条件、运行契约、
Step 0–6 可复制命令、必做范围与覆盖规则、读图/读表规则、异常降级）。

**文件清单**（文本文件约 16 个，约 90 KB，无二进制、无符号链接）：

| 目录 | 内容 |
|---|---|
| `SKILL.md` | 主流程与全部规则 |
| `scripts/probe_env.py` | 探测图像解码（Pillow / stdlib PNG）、OCR、PDF 工具与库 |
| `scripts/discover_input.py` | 解析 `case.json` 的 `organizer_supplied_scope`（必做图片 + sha256、必做表 id、unprovided、completion、source_fidelity），校验图片存在/哈希，列材料 JSON |
| `scripts/tables.py` | 在 material JSON 中定位每个必做表 id，规范化 `columns/rows`/`literal_text`/`flat_text`，写 `tables.json`/`tables.md` |
| `scripts/imgio.py` | 纯标准库 PNG 解码（灰度/RGB/RGBA、5 种 filter）与 PNG 写出；Pillow 可用时自动用 Pillow；JPEG/GIF/BMP/WEBP 头解析 |
| `scripts/figure_tools.py` | `inspect` / `stats` / `crop`（放大）/ `probe` / `column` / `row`（暗像素段找线）/ `bbox` |
| `scripts/calibrate.py` | 线性/对数轴两点标定、像素↔数值互算、±像素误差传播、`--check-json` |
| `scripts/validate_result.py` | 硬门禁：必做图片/表覆盖、sha256、图型/轴/单位状态/点证据、字面表逐格一致、claims 类型与来源绑定、unprovided 不构造、状态一致性 |
| `scripts/build_result.py` | 生成 `reading_report.md`、`figures.json`、`tables.json`、`claims.json`、`evidence.json`、`run_notes.md`、`result.json` |
| `scripts/srclib.py` | 哈希、文本规范化、逐字子串校验、文件遍历 |
| `scripts/selfcheck.py` | 合成 PNG+表+图注端到端自检（59 项断言，含 23 个负例） |
| `reference/figure_reading_rules.md` | 图型分类、轴/单位/对数轴/双轴、系列/点/误差线、比例尺、精度与边界 |
| `reference/table_fidelity.md` | 字面表定位、逐格保真、表上 claim 引用规则 |
| `reference/reading_schema.md` | `reading.json` 字段与 `result.json` 映射 |
| `reference/guardrails.md` | 只依据包内材料、修订 v2 的真实材料优先、异常处置、读数纪律 |
| `templates/reading.template.json` | 可直接改写的骨架 |
| `examples/` | 合成输入（PNG 由自检生成）+ 示例输出（明确标注示例） |

**关键设计（对准评分点）**：

- **实际效果·完成度/完整性**：`figures[]` 必须覆盖 `organizer_supplied_scope.required_actual_image_files`
  每一张（sha256 对上文件），`tables[]` 必须覆盖每一个 `required_literal_source_table_ids`；
  每图的轴/单位/图例/系列/点/误差线/特征/定性解读/限制均有固定字段；每张表逐字保留列与行；
  未给像素的图只进 `unprovided_figures`。
- **正确性**：轴类型与单位必须显式（`scale` + `unit` + `unit_status`；未标单位要 `note` 且进
  不确定性，不当无量纲）；照片/示意图 `quantitative=false` 且写原因；表列/行逐格比对源表，
  改一个数字/表头即拒收；`direct_read` 的表结论必须引到该表 `flat_text` 的逐字片段。
- **可核验性**：每个数值点带 `evidence.method`（tick-read / pixel-calibrated / visual-estimate）
  与 `evidence.location`；`calibrate.py` 可复算线性/对数标定与 ±像素误差；报告逐项列出定位、
  读取方式与限制；`unprovided_figures` 禁止携带构造的点/轴/序列/数值。
- **误报控制**：claim 的 `kind` 三分类强制——推断必须给 `basis`，无法确定必须给 `why_not`，
  直接可读必须绑定来源；`source_id` 不在输入图片/表集合中即拒收；未标单位、误差线缺失、
  图例缺失、重叠/过曝写入 `limitations`/`uncertainties`。
- **创新增益**：纯标准库 PNG 解码 + 裁剪放大 + 行列暗像素扫描 + 线性/对数刻度标定，使
  文本模型/受限运行时也能做像素级核对；「轴类型/单位状态机 + 读取方式 + 逐格表保真 +
  unprovided 不构造」形成通用方案缺失的链式约束。
- **可靠体验**：Step 0–6 命令可复制；sha 预检失败退出码 2 并记录；格式/解码/缺图/无轴/对数轴/
  双轴/缺表/超长/重复运行都有降级表；状态只下调不上调；中间二进制只写 work。
- **生态贡献**：schema + 模板 + 检查点 + 合成示例 + 59 项自检 + 公开 GitHub 目录；无案例
  硬编码，可换图/表直接复用。

## 好效果

**本地证据（真实执行）**：macOS，Python 3.14.6，仅标准库。

```bash
cd batch/harbor_sweep/challenge-f35e4ca5
PYTHONDONTWRITEBYTECODE=1 python3 outputs/scripts/selfcheck.py --work work --publish-example
```

最终输出：`RESULT: PASS (59/59 checks)`。

合成案例（自造，非正式案例）：自检在 work 下生成 320×240 的 PNG 折线图（像素轴框
x:40→300 对应 0→10、y:200→20 对应 0→10，蓝线 y=x）、含两张虚构表的 `material.json`
（SYN-P001/SYN-P002）和「Figure 2 仅图注」的文字，按 `case.template.json` 的
`organizer_supplied_scope` 运行：

- **输入预检**：`discover_input.py` 解析必做图片 sha256（ok）、两个必做表 id、状态枚举；
  `tables.py` 找到两表、行逐字（`["PLA","45.2","3.1"]`）。
- **图像与标定**：stdlib PNG 解码 320×240；`column --x 170` 找到曲线在 y≈110；`crop` 放大写 work；
  `calibrate.py` 线性 170px→5、对数 200px→10、正反算往返一致。
- **正例**：1 图（`line_plot`、定量、2 轴、3 点带 `pixel-calibrated` 证据）+ 2 字面表 +
  5 条 claims（表直接读、图直接读、推断、无法确定各类型）+ 1 个未提供图 → 校验 PASS；
  `result.json` 含 `case_id`、`status=answered`、5 个契约字段；报告含必做图片/两表/Figure 2
  缺口/字面数值；输出目录只有 `.md/.json`。
- **负例（23 个，均被拒）**：缺必做图、sha 不符、非法图型、定量图无轴、轴缺 `unit_status`、
  未标单位无 note、点缺读取方式、非定量无原因、表行被改、表头被改、虚构表 id、缺必做表、
  表直接读 quote 不在表、claim 来源不存在、图直接读缺方法、推断缺 basis、无法确定缺 why_not、
  必做图被列成 unprovided、unprovided 带构造点、claims 为空、uncertainties 类型错、
  status=answered 但缺表、claim_id 重复。
- **拒绝产出**：无 `reading.json` 时 `build_result.py` 退出非 0 且不写 `result.json`。

**与基础 Agent 的对照（设计）**：平台在 3 个固定案例上各跑基础 Agent 与 Skill Agent（3 次重复）。
本 Skill 的预期增益：必做对象覆盖表防止漏图漏表；字面表逐格比对防止改数；轴类型/单位状态机
防止 mV/V、对数/线性混淆；点级读取方式与像素标定让读数可复算；未给像素的图不构造。
**当前未提交、未在平台隐藏案例运行，无平台分数**；以上数字全部来自合成材料。
