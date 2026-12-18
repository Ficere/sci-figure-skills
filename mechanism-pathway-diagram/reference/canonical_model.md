# canonical.json — 机制图单一事实源（schema 与命名规则）

渲染器、`changes.md`、SVG `<metadata>`、`content_map.json` 全部由它生成。改图 = 改它 +
重渲染，不手改 PNG。

## 顶层

```json
{
  "case_id": "DY-MECH-01",
  "diagram_type": "mechanism",
  "title": "EGFR–MAPK signaling pathway",
  "subtitle": "source: paper.md",
  "layout": {"orientation": "portrait"},
  "compartments": [ ... ],
  "entities": [ ... ],
  "interactions": [ ... ],
  "legend": [ ... ],
  "data_encoding": [ ... ],
  "annotations": [{"text": "...", "source": "paper.md#L2"}],
  "uncertainties": ["..."],
  "provenance": [{"what": "...", "how": "..."}]
}
```

- `layout.orientation`：`portrait`（默认）= 区室横行自上而下堆叠（胞外→膜→胞质→核）；
  `landscape` = 区室竖列从左到右。注意这是**区室堆叠方向**，画布宽高由实体数量决定，
  不保证高>宽。
- `annotations`/`uncertainties` 以脚注形式印在图底部（各最多 4 条），全部写入
  `changes.md`；`uncertainties` 还进入 `result.json.exceptions`。

## compartments

```json
{"id": "membrane", "label": "细胞膜 Plasma membrane", "kind": "membrane", "order": 2}
```

`kind` ∈ `extracellular`、`extracellular_matrix`、`membrane`、`cytoplasm`、`nucleus`、
`organelle`、`other`。按 `order` 从小到大排列；`membrane` 区室用淡黄底+虚线双层显示。

## entities

```json
{"id": "EGFR", "label": "human EGFR", "sublabel": "受体酪氨酸激酶 (RTK)",
 "entity_type": "receptor", "compartment": "membrane",
 "membrane_spanning": true, "species": "human", "id_source": "UniProt:P00533",
 "aliases": ["ERBB1", "HER1"], "value": 2.1, "unit": "log2FC",
 "source": "paper.md#L4", "evidence": "与细胞膜上的受体 EGFR 结合"}
```

- `entity_type`：`ligand`（配体）、`receptor`（受体）、`protein`（蛋白）、`gene`（基因，
  图上斜体）、`complex`（复合物，双线框）、`family`（家族，虚线框）、`metabolite`（椭圆）、
  `cell_type`（椭圆）、`organelle`（椭圆）、`other`。
- `label`：图上的名称。**全图唯一（忽略大小写）**——同名基因与蛋白必须区分写法：
  基因用斜体符号 `TP53`/`MYC`，蛋白用 `p53 protein`/`p-ERK`；不同物种用 `human EGFR`
  前缀（`species` 写在 label 里或图例说明，否则校验给警告）。
- `compartment`：必须是 `compartments` 里的 id。
- `membrane_spanning: true`：**必须**放在 `kind: membrane` 的区室（校验硬错误）；图上会画
  TM 短棒与「跨膜 TM」标记。
- `sublabel`：一句话角色（「衔接蛋白」「转录因子」「受体酪氨酸激酶 (RTK)」）；`id_source`
  权威命名（UniProt/HGNC/NCBI/Ensembl…）；`aliases` 同义名/旧名（记录，不画）；
  `value`+`unit` 数据值（画成「值: …」并用于数据编码）。
- `source`+`evidence`：`file#Lx`/`#Lx-Ly` + 原文摘录（可 `...` 跨行），校验回读核对。
- **带内排序**：同一区室内按 `entities` 数组顺序从左到右排；把通路上游放前面。

## interactions

```json
{"id": "i1", "source": "EGF", "target": "EGFR", "kind": "binding",
 "style": "both", "label": "配体结合", "evidence_level": "strong",
 "confidence": 0.95, "source_ref": "paper.md#L4",
 "evidence": "配体 EGF 与细胞膜上的受体 EGFR 结合"}
```

- `kind`：`activation`（激活）、`inhibition`（抑制，T 形端）、`phosphorylation`（磷酸化，
  带 P 标记）、`ubiquitination`（泛素化，带 Ub 标记）、`binding`（结合，双向）、
  `recruitment`（募集）、`transport`（转运/易位，应跨区室）、`expression`（表达）、
  `degradation`（降解）、`feedback`（反馈）、`other`。
- `style`（可选）：`arrow`、`inhibit`、`both`、`dashed`、`dotted`、`none`；省略时按
  `kind` 的默认线型；若 `evidence_level` 为 `weak` → 虚线、`inferred` → 点线（未显式给
  `style` 时）。
- `evidence_level`：`strong`/`moderate`/`weak`/`inferred`/`reported`。图例按出现的等级
  自动追加说明（strong/moderate 实线、weak 虚线、inferred 点线）。
- `confidence`（可选）：0–1，越界校验报错；可写入 `label` 或图例说明，不单独画。
- 方向：`source → target`；「X 抑制 Y」必须是 X→Y 且 `kind: inhibition`，不能反。
- 自环/反馈：允许 `kind: feedback/activation/inhibition`；画成节点下方的小回环。
- `source_ref` + `evidence`：来源行与原文摘录，校验回读核对。
- 跨区室：相邻区室直接穿过间隙；跨多区室走侧通道；`transport` 同区室会警告（核对方向/
  区室）。

## legend

```json
[{"key": "gene", "label": "基因（斜体）", "kind": "entity"},
 {"key": "inhibition", "label": "抑制（T 形端）", "kind": "edge"},
 {"key": "phosphorylation", "label": "磷酸化（P 标记）", "kind": "edge"}]
```

- `key` = 用到的 `entity_type` 或 `interaction kind`（例：`gene`、`inhibition`）。
- 必须覆盖用到的每个类型（未知类型校验报错，已知类型缺失会被默认补齐并记入
  `legend_auto_filled`）。`label` 写清图形/端点/线型含义。
- `data_encoding` 与证据等级会自动追加图例项，无需手写。

## data_encoding

```json
[{"channel": "node_color", "label": "log2FC", "unit": "",
  "meaning": "颜色越深表达越高",
  "mapping": [{"key": "EGFR", "value": 2.1}, {"key": "MYC", "value": 1.8}],
  "source": "paper.md#L22"}]
```

`channel` ∈ `node_size`（实体整体缩放）、`node_color`（填充随数值加深）、`edge_width`
（线宽）、`edge_color`（连线颜色）。`mapping.key` 为实体 id（node_*）或相互作用 id
（edge_*），`value` 必须数字且来自材料；`unit`/`meaning` 进图例。不得把不同单位混在一个
映射里。
