# 来源与修改记录 — synthetic-apparatus-01

**图题**：实验装置与物料流向（合成示例）
**图类型**：apparatus ｜ **版面**：landscape

## 1. 摘要

按输入材料抽取实体与连接，渲染为可编辑分层 SVG（单一事实源）并导出 PNG/PDF；每个节点与边均带来源定位（file#Lx）与原文摘录，渲染后逐项校验。

## 2. 科学实体（7 个，全部来自输入）

| # | id | 标签 | 类型 | 分区 | 来源 | 原文摘录 |
|---|---|---|---|---|---|---|
| 1 | V1 | 进样瓶 V1 | material | z1 | apparatus.md#L4 | 进样瓶 V1（规格 2 mL） |
| 2 | P1 | 注射泵 P1 | device | z1 | apparatus.md#L5 | 注射泵 P1（流量 5–500 µL/min） |
| 3 | M1 | 混合器 M1 | device | z2 | apparatus.md#L6 | 混合器 M1（死体积 20 µL） |
| 4 | R1 | 反应柱 R1 | device | z2 | apparatus.md#L7 | 反应柱 R1（内径 4.6 mm，长度 150 mm） |
| 5 | D1 | 紫外检测器 D1 | device | z3 | apparatus.md#L8 | 紫外检测器 D1（波长 280 nm） |
| 6 | C1 | 馏分收集器 C1 | device | z3 | apparatus.md#L9 | 馏分收集器 C1（16 通道） |
| 7 | W1 | 废液瓶 W1 | material | z3 | apparatus.md#L17 | 废液经馏分收集器 C1 出口排入废液瓶 W1 |

## 3. 连接与流向（6 条）

| # | id | 起点 → 终点 | 类型/线型 | 标签 | 来源 | 原文摘录 |
|---|---|---|---|---|---|---|
| 1 | e1 | V1 → P1 | flow / default | 样品 | apparatus.md#L12 | 进样瓶 V1 中的样品通过管路连接到注射泵 P1 的入口 |
| 2 | e2 | P1 → M1 | flow / default | PEEK 管路 | apparatus.md#L13 | 注射泵 P1 出口经 PEEK 管路接入混合器 M1 入口 |
| 3 | e3 | M1 → R1 | flow / default | 37 °C | apparatus.md#L14 | 混合器 M1 出口连接到反应柱 R1 入口，柱温保持 37 °C |
| 4 | e4 | R1 → D1 | flow / default | 柱流出液 | apparatus.md#L15 | 反应柱 R1 出口接入紫外检测器 D1 |
| 5 | e5 | D1 → C1 | flow / default | 检测后流出液 | apparatus.md#L16 | 紫外检测器 D1 出口流入馏分收集器 C1 |
| 6 | e6 | C1 → W1 | waste / default | 废液 | apparatus.md#L17 | 废液经馏分收集器 C1 出口排入废液瓶 W1 |

## 4. 图例与数据编码

| key | 说明 | 类别 | 自定义样式/颜色 |
|---|---|---|---|
| device | 装置/部件 | node |   |
| material | 物料/容器 | node |   |
| flow | 物料流（实线箭头） | edge |   |
| waste | 废液/排出（虚线箭头） | edge |   |

### 数据编码（颜色/大小/粗细 ← 数据值）

- `node_size`（通量评分（合成））← P1=0.9, M1=0.4, R1=0.7

## 5. 版面与导出

- 画布：1146 × 756 px（landscape）
- 节点 7 / 边 6 / 分区 3；低侧通道 0，高侧通道 0
- 渲染后端：SVG=figlib.render_svg，PNG=PIL(primary) x2，PDF=pillow-raster(300dpi)（vector=False）
- SVG 图层：layer-zones, layer-edges, layer-nodes, layer-legend, layer-annotations；每个节点/边为命名组，`<metadata>` 内嵌来源清单。
- 字体：主字体 `/Library/Fonts/Arial Unicode.ttf`，粗体 `/Library/Fonts/Arial Unicode.ttf`；SVG 用 font-family 回退，PDF 向量导出时随文嵌入。
- 自动补齐的图例项（未在 canonical 显式声明，语义来自默认映射）：encoding:node_size

## 6. 自检与校验

- 内容模型校验：PASS（nodes=7 edges=6，引用校验 13 条，缺失引用 0，不可解析 0）
- 渲染后复核：节点 7/7、边 6/6 均已绘制（layout_report 对账）。
- 图表格式检查见 `result.json` 的 `checks`：SVG 可解析、PNG 非空白且方向一致、PDF 文件头有效、图例项齐全。

## 7. 不确定性与材料缺口

- 输入材料在本次抽取范围内未发现缺口或冲突。

## 8. 版本与文件

- {"what": "entity/edge extraction", "how": "extract_materials.py candidates + manual confirmation against apparatus.md"}
- {"what": "data encoding", "how": "通量评分 from apparatus.md#L20 (synthetic)"}
- 生成器：apparatus-route-diagram/1.0
- 文件路径与 sha256 见 `result.json` 的 `files`。
