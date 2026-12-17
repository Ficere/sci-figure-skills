---
name: relation-figure-arrow-relayout
description: 修正科研关系图（流程图/框架图/机制示意图）中连错或画反的箭头，并按目标要求把横版/竖版重排成清晰可用的 PNG；适用于输入含原图、正确节点关系清单与目标版面要求的场景（箭头校正、关系图重排、机制图竖排、flowchart/framework diagram relayout）。
---

# 科研关系图：箭头校正与版面重排

把「已有关系图 + 正确节点/关系清单 + 目标版面」变成一张**箭头全对、内容完整、
清晰可读、可直接使用**的新图。核心做法：先把输入归一成一份可核对的
`canonical.json` 内容模型，再用确定性分层布局重绘并逐项校验，而不是让生图模型
"凭印象改图"。

## 何时使用

触发示例：「这张机制图箭头连错了，按 relations.json 修正」「把横版流程图改成竖版」
「重排关系图并保留所有节点和关系」「fix arrow endpoints/directions and re-layout
the diagram」。反例（不要用本 Skill）：需要重新做科学判断、要新增/删减科学关系；
只要局部改一个颜色或文字（用局部编辑/文字排版 Skill）；要恢复曲线数据。

## 不变量（任何一步都不能破）

1. **科学关系只来自输入**：节点、标签、关系方向与含义以 `relations.json`（及
   `capability_scope.json` / `task.md`）为准；不新增、不删除、不改写关系。
2. **不删内容腾空间**：节点、标签、关系必须全部保留；长标签用换行/缩字号解决。
3. **版面按题目要求**：`portrait` ↔ 竖版，`landscape` ↔ 横版；不确定时沿用原图方向。
4. **交付真实产物**：`/app/output/figure.png`（真实 PNG）+ `changes.md` + 满足
   `output_contract` 的 `result.json`；不交"建议"、不交预置答案。
5. **不编造**：看不清/缺字段就如实写进 `changes.md` 的限制，并用输入里的 id/占位标签
   保留结构，绝不臆造学科结论。

## 运行契约（以 `/input/case.json` 为准）

- 输入：`/input/case.json`、`/input/task.md`、`/input/original.png`、
  `/input/relations.json`、`/input/capability_scope.json`，以及 `/input` 下其他 json。
- 输出：`/app/output/` 下按 `output_contract`；本族通常为 `figure.png` + `changes.md`。
- 工作目录：`/app/work`（中间产物都放这里）。
- `result.json` 必须有 `case_id` 和 `output_contract` 的每个字段；字段值用契约里的
  相对路径（如 `"figure.png"`），绝对路径放在额外的 `absolute_paths` 里。
- Skill 目录：`/skills/weekly-skill`。脚本只依赖 Python 3 + Pillow；没有 Pillow 时
  会退回 SVG + 外部光栅化器（见"环境与降级"）。

## 工作流（按顺序执行，不要跳步）

### Step 0 — 侦察环境（10 秒）

```bash
SKILL=/skills/weekly-skill; W=/app/work; O=/app/output
mkdir -p "$W" "$O"
python3 "$SKILL/scripts/probe_env.py" --work "$W"
```

记下 `render route` 与 `CJK font`。若 `render route: NO_RASTER_BACKEND` 或 CJK 字体缺失，
先看文末"环境与降级"，不要硬跑。

### Step 1 — 读题、读输入

```bash
python3 "$SKILL/scripts/read_case.py" --input /input --work "$W" --suggest-canonical
python3 "$SKILL/scripts/inspect_image.py" --image /input/original.png --ocr --out "$W/image_report.json"
```

- 完整读 `/input/task.md`（不要只看摘要）和 `/input/capability_scope.json`。
- 用一下 `/input/case.json` 的 `output_contract` 确认要交哪些文件。
- `$W/canonical.suggested.json` 只是启发式草稿；**必须核对**后再用。

### Step 2 — 建 canonical.json（本 Skill 的"单一事实源"）

按 `reference/canonical_model.md` 的 schema 写 `/app/work/canonical.json`：

- `layout.orientation`：从 task/capability 读出竖版/横版；没写就用 `image_report.json`
  的 `orientation`，并在 `changes.md` 说明。
- `nodes`：`relations.json` 里的每个节点 + **原图可见的标签**（用你的看图能力，或
  `--ocr` 的结果，逐字核对大小写/上下标/希腊字母/单位）。缺标签时用输入 id 占位并记录。
- `edges`：逐条抄 `source`/`target`/含义；`style` 按语义映射：
  抑制/阻断 → `inhibit`；虚线/间接 → `dashed`；双向/互作 → `both`；普通 → `arrow`。
- 若题目要求「保持原排布、只修箭头」：给节点加 `layer`/`order` 并把
  `layout.use_hints` 设为 `true`。
- 标题/图注只保留输入里真实存在的；不要自拟。

然后：

```bash
python3 "$SKILL/scripts/validate_canonical.py" --canonical "$W/canonical.json"
```

必须 `RESULT: PASS`；有 `ERROR` 先修内容模型。

### Step 3 — 渲染

```bash
python3 "$SKILL/scripts/draw_relation_figure.py" \
  --canonical "$W/canonical.json" --out-png "$O/figure.png" \
  --out-svg "$W/figure.svg" --report "$W/layout_report.json"
```

渲染器会：按有向图分层（环用 SCC 缩并）→ 重心法排序 → 自动换行/缩字号 → 直线/走廊
正交连线 + 正确箭头（→、⊣、双向、虚线）→ 边标签避让 → 标题/图注 → PNG + SVG。
`layout_report.json` 记录每个节点的 bbox 与每条边的起止/线型/路径。

### Step 4 — 看图自检（关键）

能看图就**打开 `$O/figure.png` 实际看**，逐项检查：

1. 与 `relations.json` 对账：每条关系的起止、方向、线型都对；
2. 每个节点/标签都在、没有被裁切；长标签已换行；
3. 节点不重叠、边不穿节点文字、边标签不压节点、没有跑到画布外；
4. 版式方向正确（竖版高>宽 / 横版宽>高），版面清楚。
   发现问题就改 `canonical.json`（例如拆 `sublabel`、调 `layer/order`、加 `\n`）后重跑
   Step 3；不要直接改 PNG。

如果模型/环境不能看图：用 `layout_report.json` 核对节点数与边数、方向与 canonical 完全
一致，并用 `inspect_image.py --image "$O/figure.png"` 看尺寸/非空白；在 `changes.md`
如实写「未做人工目视验证」。

### Step 5 — 写修改说明 + 交付门禁

可选：写 `/app/work/changes_spec.json`（`summary` / `layout_change` / `preserved` /
`limitations`），`finalize.py` 会把 canonical 的节点与关系表合并进 `changes.md`。
不写也会生成结构化说明；已有手写的 `changes.md` 则保留。

```bash
python3 "$SKILL/scripts/finalize.py" --input /input --work "$W" --output "$O"
```

输出 `RESULT: PASS` 才算完成。它检查：必需产物存在且非空、`figure.png` 是合法且
非空白的 PNG、方向与 `layout.orientation` 一致、`layout_report` 的节点/边数与
canonical 一致、写出 `result.json`。

### Step 6 — 收尾

- `ls -l /app/output` 对照 `output_contract` 逐字段确认；不要放题目没要求的产物。
- 不要提交/上传任何东西；只交 `/app/output`。
- 可选：`python3 "$SKILL/scripts/selfcheck.py" --work "$W"` 会造一份合成样例跑通
  全链路（不需要外部数据），用于确认环境与脚本完好。

## 版式与箭头规则（渲染器内置，改图时知道即可）

- 分层：有向边 `A->B` 让 B 在 A 的下一层；环用强连通分量缩并，避免无限回边。
  同层节点按邻居重心排序，稳定确定性（相同输入 → 字节一致的 PNG）。
- 跨层边：相邻层走直线；跨多层走外侧走廊 + 层间空档的正交折线，不穿节点。
- 同层边：从上方（竖版）/左侧（横版）绕行。
- 反向成对边/重复边：横向错开 8 px 显示两条。
- 抑制边画 T 形头（⊣），双向画两端箭头，虚线画 dash。
- 节点默认圆角矩形、按 `group` 上色；颜色来自固定色板，不随案例写死。
- 长标签：自动换行 + 最小字号 19；仍放不下时优先加宽节点，绝不截断。

## 环境与降级

- **正常路径**：Python 3 + Pillow（`probe_env.py` 的 `pillow: True`）。PNG 由 Pillow 直绘，
  同时导出 SVG 便于检查/二次编辑。
- **无 Pillow**：渲染器自动导出 SVG，并尝试 `rsvg-convert` / `inkscape` / `magick` /
  `convert` / `cairosvg` 转 PNG；`probe_env.py` 会列出可用者。
- **无 CJK 字体**：`probe_env.py` 的 `font_cjk` 为空时，中文会变方框。先尝试：
  `export SCI_FIG_CJK_FONT=/path/to/NotoSansCJK-Regular.ttc`（或环境中已有的中文 TTF/TTC）；
  仍没有则改用运行时提供的**生图/编辑工具**重绘，提示词必须逐字给出全部节点标签、
  关系方向清单、目标版面（竖版/横版）与"不得增删任何节点/关系"的约束，并检查生成结果
  是否与清单一致。
- **都没有**：如实报告无法渲染，不伪造 PNG。

## 必须知道的坑

- `relations.json` 的字段名可能各不相同（`from/to`、`src/dst`、`subject/object`…）；
  草稿脚本只是启发式，**人工对账不可省**。
- 不要直接把 `canonical.suggested.json` 当成品：它可能缺节点标签（显示为 id）或把
  抑制边当普通箭头。
- 同层/跨层边多时，最易出现"边标签压节点"：看 `layout_report.json` 的 `nodes[].bbox`
  与 `edges[].points`，或直接在图上确认；必要时给该边标签清空（若输入没有该含义）或
  调整节点顺序。
- 重排版不等于可以删标签：竖版放不下时缩小字号、拆两行、加宽画布，**不能删词**。

## 文件分工

| 文件 | 作用 |
|---|---|
| `scripts/probe_env.py` | 探测 Python/Pillow/字体/外部光栅化器/OCR，写 `env_report.json` |
| `scripts/read_case.py` | 校验输入哈希、汇总 JSON、生成关系模型草稿 |
| `scripts/inspect_image.py` | 原图尺寸/方向/背景/主色 + 可选 OCR + 两图差异 |
| `scripts/validate_canonical.py` | 校验内容模型（id 唯一、端点存在、方向/版面字段） |
| `scripts/draw_relation_figure.py` | 确定性分层布局 + PNG/SVG 渲染 + `layout_report.json` |
| `scripts/finalize.py` | 生成 `changes.md` + `result.json` + 交付门禁 |
| `scripts/selfcheck.py` | 合成样例端到端自检（不依赖隐藏案例） |
| `scripts/figlib.py` | 字体查找、换行测量、图元绘制、PNG/SVG 双后端 |
| `reference/*.md` | 输入契约、canonical 模型、逐条质量清单 |

## 限制

- 适合**节点-关系型**图（流程图、框架图、机制示意图）；不适合需要保留照片/复杂插画
  像素级细节的场景（那种情况用局部编辑类 Skill 或生图工具）。
- 布局是通用分层布局，不保证复刻原图的精确坐标；需要原排布时用 `layer/order` 提示。
- 没有自动 OCR 时，节点标签需要看图/模型视觉或人工从输入 JSON 获取。
