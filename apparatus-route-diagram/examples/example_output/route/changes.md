# 来源与修改记录 — synthetic-route-01

**图题**：技术路线（合成示例）
**图类型**：route ｜ **版面**：portrait

## 1. 摘要

按输入材料抽取实体与连接，渲染为可编辑分层 SVG（单一事实源）并导出 PNG/PDF；每个节点与边均带来源定位（file#Lx）与原文摘录，渲染后逐项校验。

## 2. 科学实体（10 个，全部来自输入）

| # | id | 标签 | 类型 | 分区 | 来源 | 原文摘录 |
|---|---|---|---|---|---|---|
| 1 | s1 | 采集样品并标定浓度 | step | z1 | route.md#L4 | 任务：采集样品并标定浓度 |
| 2 | o1 | 样品批次表 | output | z1 | route.md#L5 | 输出：样品批次表 |
| 3 | s2 | 连接管路并完成气密性测试 | step | z2 | route.md#L8 | 任务：连接管路并完成气密性测试 |
| 4 | o2 | 装配记录 | output | z2 | route.md#L9 | 输出：装配记录 |
| 5 | qc2 | 气密性判定 | decision | z2 | route.md#L24 | 若气密性测试合格，则进入阶段 3 |
| 6 | s3 | 运行反应并采集 UV 信号 | step | z3 | route.md#L12 | 任务：运行反应并采集 UV 信号 |
| 7 | o3 | 原始色谱数据 | output | z3 | route.md#L13 | 输出：原始色谱数据 |
| 8 | qc3 | 回收率判定 | decision | z3 | route.md#L23 | 若回收率低于 90%，则返回阶段 2 重新调试 |
| 9 | s4 | 积分峰面积并归档结果 | step | z4 | route.md#L16 | 任务：积分峰面积并归档结果 |
| 10 | o4 | 结果表 | output | z4 | route.md#L17 | 输出：结果表 |

## 3. 连接与流向（11 条）

| # | id | 起点 → 终点 | 类型/线型 | 标签 | 来源 | 原文摘录 |
|---|---|---|---|---|---|---|
| 1 | e1 | s1 → s2 | flow / default | 样品批次表 | route.md#L20 | 阶段 1 输出样品批次表，作为阶段 2 的输入 |
| 2 | e2 | s2 → s3 | flow / default | 装配记录 | route.md#L21 | 阶段 2 输出装配记录，作为阶段 3 的输入 |
| 3 | e3 | s3 → s4 | flow / default | 原始色谱数据 | route.md#L22 | 阶段 3 输出原始色谱数据，作为阶段 4 的输入 |
| 4 | e4 | s1 → o1 | flow / default | 输出 | route.md#L5 | 输出：样品批次表 |
| 5 | e5 | s2 → o2 | flow / default | 输出 | route.md#L9 | 输出：装配记录 |
| 6 | e6 | s3 → o3 | flow / default | 输出 | route.md#L13 | 输出：原始色谱数据 |
| 7 | e7 | s4 → o4 | flow / default | 输出 | route.md#L17 | 输出：结果表 |
| 8 | e8 | s2 → qc2 | flow / default | 判定 | route.md#L24 | 若气密性测试合格，则进入阶段 3 |
| 9 | e9 | qc2 → s3 | flow / default | 合格 | route.md#L24 | 若气密性测试合格，则进入阶段 3 |
| 10 | e10 | s3 → qc3 | flow / default | 判定 | route.md#L23 | 若回收率低于 90%，则返回阶段 2 重新调试 |
| 11 | e11 | qc3 → s2 | feedback / default | 返回重新调试 | route.md#L23 | 若回收率低于 90%，则返回阶段 2 重新调试 |

## 4. 图例与数据编码

| key | 说明 | 类别 | 自定义样式/颜色 |
|---|---|---|---|
| step | 步骤/任务 | node |   |
| output | 输出/产物 | node |   |
| decision | 判定/决策 | node |   |
| flow | 推进/输入输出 | edge |   |
| feedback | 反馈/回流（虚线） | edge |   |

- 未使用数据编码（无颜色/大小/粗细映射）。

## 5. 版面与导出

- 画布：900 × 1218 px（portrait）
- 节点 10 / 边 11 / 分区 4；低侧通道 0，高侧通道 1
- 渲染后端：SVG=figlib.render_svg，PNG=PIL(primary) x2，PDF=pillow-raster(300dpi)（vector=False）
- SVG 图层：layer-zones, layer-edges, layer-nodes, layer-legend, layer-annotations；每个节点/边为命名组，`<metadata>` 内嵌来源清单。
- 字体：主字体 `/Library/Fonts/Arial Unicode.ttf`，粗体 `/Library/Fonts/Arial Unicode.ttf`；SVG 用 font-family 回退，PDF 向量导出时随文嵌入。

## 6. 自检与校验

- 内容模型校验：PASS（nodes=10 edges=11，引用校验 21 条，缺失引用 0，不可解析 0）
- 渲染后复核：节点 10/10、边 11/11 均已绘制（layout_report 对账）。
- 图表格式检查见 `result.json` 的 `checks`：SVG 可解析、PNG 非空白且方向一致、PDF 文件头有效、图例项齐全。

## 7. 不确定性与材料缺口

- 输入材料在本次抽取范围内未发现缺口或冲突。

## 8. 版本与文件

- {"what": "stage/task extraction", "how": "extract_materials.py candidates + manual confirmation against route.md"}
- {"what": "feedback loop", "how": "route.md#L23 marked as feedback to keep the return path explicit"}
- 生成器：apparatus-route-diagram/1.0
- 文件路径与 sha256 见 `result.json` 的 `files`。
