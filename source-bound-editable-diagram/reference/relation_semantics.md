# 关系语义与图形语法

图的"科学正确性"首先取决于关系类型与方向画对。规则：

## 1. 类型 ↔ 图形

| type | 线型 | 端头 | 语义 | 常见原文 cue |
|---|---|---|---|---|
| `activates` | 实线 | 箭头 → | 激活/促进/诱导/上调/增强 | activates, promotes, induces, upregulates, 激活、促进、诱导、上调 |
| `inhibits` | 虚线 | T 形 ⊣ | 抑制/阻断/下调/拮抗 | inhibits, suppresses, blocks, represses, 抑制、阻断、下调 |
| `binds` | 实线 | 箭头 → | 结合/互作（若对称用 `associates`） | binds (to), interacts with, 结合、互作 |
| `phosphorylates` | 实线 | 箭头 → | 磷酸化（label 可写位点如 "P-Y705"） | phosphorylates, 磷酸化 |
| `transports` | 实线 | 箭头 → | 转运/转位/分泌/入核 | transports, translocates, imports, exports, 转运、转位、分泌 |
| `expresses` | 实线 | 箭头 → | 表达/编码 | expresses, encodes, 表达、编码 |
| `contains` | 实线 | 箭头 → | 包含/组成（层级），不要画成并列 | contains, comprises, includes, 包含 |
| `leads_to` | 实线 | 箭头 → | 因果/时序/导致 | leads to, causes, drives, 导致、引起 |
| `associates` | 实线 | 双头 ↔ | 相关/关联/互作（无方向） | associates with, correlates with |
| `other` | 实线 | 箭头 → | 其它（label 必须写清楚原文措辞） | — |

别名（`activate/inhibit/promote/...`）会被 `norm_rel_type` 归一化；不认识的一律 `other` 并告警。

## 2. 方向与层级

- **方向 = 上游 → 下游**：`from` 是作用发出者，`to` 是接受者。"A inhibits B" 写成
  `from: A, to: B, type: inhibits`，箭头指向 B 端画 T 形（⊣ 在 B）。
- **显式 `layer`**：0 最上游，1 下游一层，以此类推。材料里有时序/区室（胞外→膜→胞质→胞核→表型），
  按材料给 `layer` 最稳；同一区室/阶段放同层，`order` 控制左右/上下顺序。
- **自动分层**（未给 `layer` 时）：SCC 缩并环 → 最长路径分层 → 重心法排序。有反馈环不会死循环，回边会走外侧
  走廊。但反馈/并行太多时自动图可能不理想——此时显式给 `layer/order`。
- **跨层/回边**：相邻层直连（中间走层间通道）；跨多层的边绕外侧走廊（不穿节点）；同层边绕该层下方；
  回边走左右走廊。`layout_report.json` 的 `edges[].points` 可逐点核对是否穿过节点框。
- **不要**：把"包含/上下级"画成并列（用 `contains` 或嵌套/分组）；把抑制画成箭头；把相关画成因果；
  给无方向的互作画单向箭头（用 `associates`）。

## 3. 标签与图例

- `label` 可以保留来源原文的动词（`suppresses`、`promotes`），但**图形语法由 type 决定**：type=`inhibits`
  时永远画 T 形（即使 label 写 "suppression"）。
- 关系标签过多会拥挤：只给关键/易误读的边写 label；其余可 `show_label:false`（SVG 里仍有 type 可查）。
- 图例（`legend`）按关系类型列出样式与颜色；**图例项必须与图上实际使用的类型一致**（没有的类型别列；
  用到的类型都要列）。缺省会自动生成；显式列出时顺序可控。
- 颜色可按类型固定（激活绿、抑制红、结合紫…）或按 `groups` 配色；同一类型/同一组保持同色。

## 4. 实体标签

- 名称写法照抄来源：`IL-6`、`IL-6R`、`PD-1`、`CD8+ T cells`、`p-STAT3 (Y705)`、`TNF-α`；基因斜体
  （若材料/期刊要求）可在 `sublabel` 或图注说明，或 `notes` 记录。
- 一个实体只出现一次；同一对象的不同写法（如 `IL6` vs `IL-6`）不要建成两个节点——统一为来源首选写法并保留
  原文 quote。
- 原文没有的基因/蛋白/浓度/时间点/细胞系/物种/单位，**绝不**为了"完整"而补上。
