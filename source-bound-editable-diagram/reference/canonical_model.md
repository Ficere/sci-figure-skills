# canonical.json — 内容模型参考

`canonical.json` 是整张图的**唯一事实源**：`validate_canonical.py` 校验它，`render_diagram.py` 按它画图，
`finalize.py` 从它生成 `provenance.json` / `changes.md` / `result.json`。渲染后不要在 PNG 上手改；要改就改
模型再重跑（幂等、可复现）。

## 顶层字段

| 字段 | 必填 | 说明 |
|---|---|---|
| `figure_id` | 建议 | 图编号（`figure03` 或 slug） |
| `title` | 可选 | 图标题；脚本居中换行绘制；**只能写材料里真实存在的信息** |
| `subfigure` | 可选 | 示意图分图字母（默认 `A`；多图时 `charts[].panel` 指定后续字母） |
| `layout` | 可选 | 见下 |
| `entities` | 示意图必填 | 实体数组 |
| `relations` | 可选 | 关系数组（有 entities 时可空，但通常需要） |
| `groups` | 可选 | 语义分组（配色 + 成员校验 + 记录） |
| `legend` | 可选 | 关系图例（缺省按出现的关系类型自动生成） |
| `charts` | 图表必填 | 数据图表数组 |
| `notes` | 可选 | 限制、冲突、未确认项（会进 changes.md / result.json） |

`entities` 与 `charts` 至少有一个。

## `layout`

| 字段 | 默认 | 说明 |
|---|---|---|
| `orientation` | `landscape` | `landscape`（宽>高）/`portrait`（高>宽）；**硬要求**，finalize 会校验 |
| `width` | 1800/1400 | 画布宽（px）；放不下时脚本自动加宽并重算 |
| `direction` | landscape→`LR`，portrait→`TB` | 示意图分层方向 |
| `show_relation_labels` | `true` | 是否画关系标签（单个关系可用 `show_label:false` 关掉） |
| `palette` | 内置 10 色 | `groups[].color` 缺省/图表缺 `color` 时的候选色板 |
| `footer` | — | 底部来源注（如 `Sources: materials/...`） |

`height` 一般不用填：脚本按内容计算并强制方向。

## `entities[]`

| 字段 | 必填 | 说明 |
|---|---|---|
| `id` | ✓ | 唯一、稳定；建议 `e_<slug>`（字母数字下划线连字符） |
| `label` | ✓ | 图中的科学名称（保留原文大小写/希腊字母/单位/上下标写法） |
| `sublabel` | 可选 | 角色/类型短说明（斜体小字） |
| `kind` | 可选 | `gene/protein/cell/organ/organism/process/compartment/molecule/drug/treatment/measurement/timepoint/other` |
| `compartment` | 可选 | 区室/阶段（如 extracellular/membrane/cytoplasm/nucleus）；同名同色 |
| `group` | 可选 | 指向 `groups[].id`，决定描边色 |
| `layer` | 建议 | 上游=0；显式给所有实体时即采纳；否则脚本自动分层 |
| `order` | 可选 | 同层排序（小的在左/上） |
| `shape` | 可选 | `box`（默认圆角矩形）/`round`（胶囊）/`ellipse` |
| `color`/`fill` | 可选 | hex 描边/填充覆盖 |
| `source` | ✓ | 溯源对象，见下 |

## `relations[]`

| 字段 | 必填 | 说明 |
|---|---|---|
| `id` | 建议 | 唯一（用于 SVG `edge-<id>` 与 provenance） |
| `from` / `to` | ✓ | 实体 id（**不是** `source`；也接受 `source_entity`/`target_entity` 别名） |
| `type` | ✓ | `activates/inhibits/binds/phosphorylates/transports/expresses/contains/leads_to/associates/other` |
| `label` | 可选 | 图上文字；缺省用类型默认标签；与 `type` 冲突时以 `label` 展示原文措辞 |
| `dashed` / `line` | 可选 | 强制虚线/实线（`inhibits` 恒虚线） |
| `color` | 可选 | hex 覆盖（缺省按类型配色） |
| `show_label` | 可选 | 单条关闭标签 |
| `source` | ✓ | 溯源对象 |

**端点键名冲突提醒**：关系里 `source` 是溯源（`{file, quote}`），端点用 `from`/`to`。写成
`"source":"e_a","target":"e_b"` 会导致端点缺失（校验报 `E_REL_NODE`）——按报错改键名即可。

## `groups[]`

`{ "id", "label", "members": [entity ids], "color": "#1f77b4", "source": {...} }`。成员必须存在。组只影响配色/
证明；包含关系本身用 `contains` 关系或分层/分组表达。

## `legend[]`

`{ "label": "Activation", "type": "activates", "style": "arrow|inhibit|both|dashed|box", "color": "#..." }`。
`type` 决定默认样式；`label` 写读者能懂的词（如材料写 "suppresses" → label 写 "Suppression" 也行，
但要与图上箭头一致）。

## `charts[]`

| 字段 | 必填 | 说明 |
|---|---|---|
| `id` | ✓ | 稳定性 id |
| `panel` | 可选 | 分图字母（缺省顺延） |
| `chart_type` | ✓ | `bar` / `grouped_bar` / `line` / `dot` |
| `title` / `x_label` / `y_label` / `y_unit` | 可选 | 标题、轴标题、单位（单位写进 y 轴标题） |
| `x` | ✓ | 分类列名 |
| `data_file` | ✓* | 相对 `/input` 的 csv/tsv；或改用 `data`（行对象数组/列对象） |
| `series[]` | ✓ | `{column, label, color, error_column}`；`column` 必须在表头，`label` 唯一（图例 1:1） |
| `error_columns` | 可选 | `{label 或 column: error_col}` 映射（与 `error_column` 二选一） |
| `show_values` | 默认柱状 true/折线 false | 数值标注 |
| `source` | 建议 | 数据文件 + 可验证 quote（如某行/表头） |

## `source` 溯源对象

```json
{"file": "materials/mechanism.md", "quote": "IL-6 activates STAT3 in CD8+ T cells.", "line": 4}
```

- `file`：相对 `/input` 路径或唯一文件名（`resolve_input_file` 会找 `/input/<path>`、`/input` 父目录、以及按
  文件名递归搜索）。
- `quote`：**原文逐字片段**（连续空白会被归一化）。校验状态：
  - `verified`：文本文件中找到 quote（记录 `line` 与文件 sha256 前 16 位）；
  - `quote_mismatch`：文本文件里找不到 → **硬错误**（`E_PROVENANCE_QUOTE`）；
  - `missing_file`：文件解析不到 → **硬错误**；
  - `unverified`：文件是二进制/没给 quote → 警告，不阻塞；
  - `note_only`：只有 `note`/`gold_standard`（如任务要求/金标准）→ 记录但视为可接受。
- 允许的附加键：`note`、`page`、`table`、`line`（提示行号；校验会以实际搜索到的行覆盖/补充）。
- 材料是 PDF/图片：`{"file":"materials/paper.pdf","note":"p.3 Fig.1 legend: ..."}`。
