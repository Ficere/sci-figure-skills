# canonical.json — 单一事实源（schema 与规则）

`canonical.json` 是图稿唯一的内容来源：渲染器只读它，`changes.md`/SVG metadata 也从它
生成。改图 = 改它再重渲染，不手改 PNG/SVG。

## 顶层

```json
{
  "case_id": "抄 case_digest.json 的 case_id",
  "diagram_type": "apparatus | route | hybrid",
  "title": "图题（来自材料或 neutrally 概括，不编造结论）",
  "subtitle": "可选：数据来源/说明",
  "layout": {"orientation": "landscape | portrait", "flow": "horizontal | vertical"},
  "zones": [{"id": "z1", "label": "阶段 1：…", "order": 1, "color": "#F7F9FC"}],
  "nodes": [ ... ],
  "edges": [ ... ],
  "legend": [ ... ],
  "data_encoding": [ ... ],
  "annotations": [{"text": "…", "source": "file.md#Lx"}],
  "uncertainties": ["材料缺口/冲突/待确认…"],
  "provenance": [{"what": "抽取/确认/改写", "how": "…"}]
}
```

- `orientation`：`landscape` = 流程从左到右（装置流程图常用）；`portrait` = 流程从上到
  下（阶段路线图常用）。题面/契约写了就照写；没写按材料结构选，写进 `changes.md`。
- `zones`：分区/阶段。`order` 越小越靠前；节点通过 `zone` 归属。没有分区时整张图自动
  每 5 个节点分一群（无标题、不声称语义）。
- `annotations`：图上的脚注（如「合成示例」「数据来源：表 1」）；`uncertainties` 会以
  「待确认: …」脚注印在图上（最多 4 条，全部写入 `changes.md`）。

## nodes

```json
{"id": "P1", "label": "注射泵 P1", "sublabel": "流量 5–500 µL/min",
 "kind": "device", "zone": "z1", "shape": "rounded",
 "ports": {"in": "样品入口", "out": "泵出口"},
 "value": 0.9, "unit": "score",
 "source": "apparatus.md#L5", "evidence": "注射泵 P1（流量 5–500 µL/min）"}
```

- `id`：图内唯一，英文/数字/短横（SVG group id 用它，如 `node-P1`）。
- `kind`：`device`（装置/部件）、`step`（步骤）、`stage`（阶段块）、`material`（物料/容器）、
  `sample`（样品）、`output`（输出/产物）、`decision`（判定）、`module`（模块）、
  `milestone`（里程碑）、`entity`、`other`。
- `shape`：`rounded`（默认）、`box`、`oval`、`pill`、`diamond`、`underline`；不写按 kind
  自动（material/sample/entity→椭圆，其余圆角）。
- `ports`：接口名（装置图用）。图上画入/出口圆点并显示「入口: x · 出口: y」。
- `value`+`unit`：材料里明确给出的数值（画成节点底部「值: …」）；不要把不同单位混在
  同一个 `data_encoding` 里。
- `source` + `evidence`：`source` 为 `相对路径#L行号`（可 `#L12-L14`）；`evidence` 是
  **原文摘录**（可跨行用 `...` 连接）。`validate_canonical.py` 回读源文件核对。
- 同一分区里节点按 `nodes` 数组顺序自上而下（landscape）或自左而右（portrait）。

## edges

```json
{"id": "e2", "source": "P1", "target": "M1",
 "kind": "flow | signal | control | energy | data | feedback | waste | dependency | inhibit",
 "style": "arrow | inhibit | both | dashed | dotted | none",
 "label": "PEEK 管路", "line_width": 2.5, "color": "#1F4E79",
 "source_ref": "apparatus.md#L13",
 "evidence": "注射泵 P1 出口经 PEEK 管路接入混合器 M1 入口"}
```

- 方向 = `source → target`，箭头画在 target 一端（`style: both` 两端都有）。
- `style` 省略时：flow/signal/control/energy/dependency → `arrow`；inhibit → `inhibit`
  （T 形端）；feedback/data/waste → `dashed`。
- 技术路线（`diagram_type` 为 route/hybrid 且节点有 `zone`）里：**跨阶段往回走**的边
  必须 `kind: feedback`（或 control/inhibit），否则校验报错（方向画反是致命语义错误）。
  任何环都必须至少含一条 feedback/control/inhibit 边；自环也应是 feedback。
- `source == target` 的自环会画成从节点右侧绕回底部的回环（仅 feedback/control/inhibit
  合理）。
- 语义建议：物料/样品/试剂的输送 = `flow`；能量/温度/光 = `energy`；控制信号/触发 =
  `control`/`signal`；数据文件/结果 = `data`；废液/排放 = `waste`；阶段先后/输入依赖 =
  `dependency`；抑制/阻断 = `inhibit`；返工/回退/重试 = `feedback`。

## legend

```json
[{"key": "device", "label": "装置/部件", "kind": "node"},
 {"key": "flow", "label": "物料流（实线箭头）", "kind": "edge", "style": "arrow", "color": "#1F4E79"}]
```

- `key` 必须等于用到的节点 `kind` 或边 `kind`（或 `style:箭头类型`，用于自定义线型）。
- 用到的每种节点 kind / 边 kind 都要有图例项（已知 kind 缺了会被默认补齐并记入
  `legend_auto_filled`；未知 kind 校验报错）。**图例项不能列出图里没出现的类型**（警告）。
- `label` 写清含义与线型，如「废液/排出（虚线箭头）」「反馈/回流（虚线）」。

## data_encoding

```json
[{"channel": "node_size", "label": "通量评分", "unit": "",
  "meaning": "节点越大评分越高",
  "mapping": [{"key": "P1", "value": 0.9}, {"key": "M1", "value": 0.4}]}]
```

- `channel` ∈ `node_size`（节点整体缩放 1.0–1.32×）、`edge_width`（线宽 1.0–1.9×）、
  `node_color`（节点填充随数值加深）、`edge_color`（连线颜色随数值加深）。
- `mapping` 的 `key` 是节点 id（node_*）或边 id（edge_*）；`value` 必须是数字；数值必须
  来自材料并在 `changes.md`/图例中说明范围。`color` 可选（显式着色）。
- 渲染器会自动在图例追加「标签: [min–max 单位]（meaning）」。

## 来源与校验约定

- 路径相对 `/input`；`resolve_material` 也接受唯一 basename。
- 摘录匹配：空白归一 + 忽略大小写 + `...`/`…` 分段包含；**不能是改写句**。
- 允许 `source: "unspecified"`（材料缺失），但必须配 `uncertainties`；`validate` 默认
  拦下，用 `--no-provenance` 仅限草稿/明确放行，且 `changes.md` 要写清。
- 数字检查：节点 `label` 中的数字若在 cited 行找不到会警告（核对行号或用 `sublabel`
  写清出处）。
