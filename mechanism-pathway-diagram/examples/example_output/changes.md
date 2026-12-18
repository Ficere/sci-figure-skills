# 来源与修改记录 — SYN-MECHANISM

**图题**：EGFR–MAPK 信号通路（合成示例）
**图类型**：机制图 / 通路图 ｜ **区室布局**：portrait

## 1. 摘要

按输入材料抽取生物实体、区室与相互作用，渲染为可编辑分层 SVG（单一事实源）并导出 PNG/PDF；每个实体/相互作用都带 file#Lx 来源与原文摘录，基因斜体、跨膜实体标注、相互作用类型与证据等级用线型/端点和图例区分，渲染后逐项校验。

## 2. 区室与定位（4 个）

| order | id | 名称 | 类型 | 成员数 |
|---|---|---|---|---|
| 1 | extracellular | 胞外空间 Extracellular space | extracellular | 1 |
| 2 | membrane | 细胞膜 Plasma membrane | membrane | 1 |
| 3 | cytoplasm | 细胞质 Cytoplasm | cytoplasm | 7 |
| 4 | nucleus | 细胞核 Nucleus | nucleus | 3 |

## 3. 生物实体（12 个，全部来自输入或权威命名）

| # | id | 名称 | 类型 | 区室 | 物种 | 跨膜 | ID 来源 | 来源 | 原文摘录 |
|---|---|---|---|---|---|---|---|---|---|
| 1 | EGF | EGF | ligand | extracellular | - | 否 | UniProt:P01133 | paper.md#L4 | 在胞外空间，配体 EGF 与细胞膜上的受体 EGFR 结合 |
| 2 | EGFR | human EGFR | receptor | membrane | human | 是 | UniProt:P00533 | paper.md#L4-L5 | 在胞外空间，配体 EGF 与细胞膜上的受体 EGFR 结合 ... EGFR 是跨膜受体，具有受体酪氨酸激酶活性 |
| 3 | GRB2 | GRB2 | protein | cytoplasm | - | 否 | UniProt:P62993 | paper.md#L8 | 在细胞质中，活化的 EGFR 募集衔接蛋白 GRB2 |
| 4 | SOS | SOS | protein | cytoplasm | - | 否 | UniProt:Q07889 | paper.md#L9 | GRB2 与鸟苷酸交换因子 SOS 结合 |
| 5 | KRAS | KRAS | protein | cytoplasm | - | 否 | UniProt:P01116 | paper.md#L10 | SOS 激活小 G 蛋白 KRAS |
| 6 | RAF | RAF | protein | cytoplasm | - | 否 | UniProt:P04049 | paper.md#L11 | KRAS 募集并激活 RAF 激酶 |
| 7 | MEK | MEK | protein | cytoplasm | - | 否 | UniProt:Q02750 | paper.md#L12 | RAF 磷酸化 MEK |
| 8 | ERK | ERK | protein | cytoplasm | - | 否 | UniProt:P28482 | paper.md#L13 | MEK 磷酸化 ERK |
| 9 | pERK | p-ERK | protein | nucleus | - | 否 | UniProt:P28482 | paper.md#L16 | 磷酸化的 ERK 易位进入细胞核，并磷酸化转录因子 ELK1 |
| 10 | ELK1 | ELK1 | protein | nucleus | - | 否 | UniProt:P19419 | paper.md#L16 | 磷酸化的 ERK 易位进入细胞核，并磷酸化转录因子 ELK1 |
| 11 | MYC | MYC | gene | nucleus | - | 否 | NCBI:4609 | paper.md#L17 | ELK1 促进基因 MYC 的表达 |
| 12 | DUSP6 | DUSP6 | protein | cytoplasm | - | 否 | UniProt:Q16828 | paper.md#L18 | ERK 促进磷酸酶 DUSP6 的表达，DUSP6 抑制 ERK（负反馈） |

- 命名约定：基因用斜体符号（如 TP53），蛋白用正体名称（如 p53 protein），复合物/家族/物种前缀在名称或物种列中写明；同名异义已避免（实体标签唯一）。

## 4. 相互作用与调控语义（13 条）

| # | id | 起点 → 终点 | 类型 | 线型 | 证据等级 | 标签 | 来源 | 原文摘录 |
|---|---|---|---|---|---|---|---|---|
| 1 | i1 | EGF → EGFR | binding | both | strong | 配体结合 | paper.md#L4 | 在胞外空间，配体 EGF 与细胞膜上的受体 EGFR 结合 |
| 2 | i2 | EGFR → GRB2 | recruitment | arrow | strong | 募集 | paper.md#L8 | 在细胞质中，活化的 EGFR 募集衔接蛋白 GRB2 |
| 3 | i3 | GRB2 → SOS | binding | both | strong | 结合 | paper.md#L9 | GRB2 与鸟苷酸交换因子 SOS 结合 |
| 4 | i4 | SOS → KRAS | activation | arrow | strong | 激活 | paper.md#L10 | SOS 激活小 G 蛋白 KRAS |
| 5 | i5 | KRAS → RAF | activation | arrow | strong | 募集并激活 | paper.md#L11 | KRAS 募集并激活 RAF 激酶 |
| 6 | i6 | RAF → MEK | phosphorylation | arrow | strong | 磷酸化 | paper.md#L12 | RAF 磷酸化 MEK |
| 7 | i7 | MEK → ERK | phosphorylation | arrow | strong | 磷酸化 | paper.md#L13 | MEK 磷酸化 ERK |
| 8 | i8 | ERK → pERK | transport | arrow | moderate | 入核转位 | paper.md#L16 | 磷酸化的 ERK 易位进入细胞核，并磷酸化转录因子 ELK1 |
| 9 | i9 | pERK → ELK1 | phosphorylation | arrow | strong | 磷酸化 | paper.md#L16 | 磷酸化的 ERK 易位进入细胞核，并磷酸化转录因子 ELK1 |
| 10 | i10 | ELK1 → MYC | expression | dashed | strong | 促进表达 | paper.md#L17 | ELK1 促进基因 MYC 的表达 |
| 11 | i11 | ERK → DUSP6 | expression | dashed | strong | 促进表达 | paper.md#L18 | ERK 促进磷酸酶 DUSP6 的表达，DUSP6 抑制 ERK（负反馈） |
| 12 | i12 | DUSP6 → ERK | inhibition | inhibit | moderate | 负反馈抑制 | paper.md#L18 | ERK 促进磷酸酶 DUSP6 的表达，DUSP6 抑制 ERK（负反馈） |
| 13 | i13 | MYC → EGFR | feedback | dotted | inferred | 反馈上调 EGFR 表达 | paper.md#L19 | MYC 可能反馈上调 EGFR 的表达（推断） |

- 证据等级分布：inferred=1, moderate=2, strong=10；weak→虚线、inferred→点线（未显式指定 style 时）。

## 5. 图例与数据编码

| key | 说明 | 类别 | 自定义样式/颜色 |
|---|---|---|---|
| ligand | 配体 | entity |   |
| receptor | 受体（加粗边框） | entity |   |
| protein | 蛋白 | entity |   |
| gene | 基因（斜体） | entity |   |
| binding | 结合（双向） | edge |   |
| activation | 激活 | edge |   |
| inhibition | 抑制（T 形端） | edge |   |
| phosphorylation | 磷酸化（P 标记） | edge |   |
| recruitment | 募集 | edge |   |
| transport | 转运/易位 | edge |   |
| expression | 表达（虚线） | edge |   |
| feedback | 反馈（虚线） | edge |   |

### 数据编码（颜色/大小/粗细 ← 数据值）

- `node_color`（log2FC（合成））← EGFR=2.1, MYC=1.8, DUSP6=-1.2

## 6. 版面与导出

- 画布：1730 × 1135 px（portrait）；PNG 输出 [1730, 1135] px（scale=1.0）
- 实体 12 / 相互作用 13 / 区室 4；侧通道 1；各区室通道 [0, 0, 0, 0]
- 渲染后端：SVG=figlib.render_svg，PNG=PIL(primary) x1，PDF=pillow-raster(300dpi)（vector=False）
- SVG 图层：layer-compartments, layer-interactions, layer-entities, layer-legend, layer-annotations；每个实体/相互作用为命名组，`<metadata>` 内嵌来源清单。
- 字体：主字体 `/Library/Fonts/Arial Unicode.ttf`，粗体 `/Library/Fonts/Arial Unicode.ttf`，斜体（基因）`/System/Library/Fonts/Supplemental/Arial Italic.ttf`。
- 自动补齐的图例项（未在 canonical 显式声明，语义来自默认映射）：evidence:strong, evidence:moderate, evidence:inferred, encoding:node_color

## 7. 自检与校验

- 内容模型校验：PASS（entities=12 interactions=13，引用校验 25 条，缺失引用 0，不可解析 0）
- 渲染后复核：实体 12/12、相互作用 13/13 均已绘制（layout_report 对账）。
- 格式检查见 `result.json` 的 `checks`：SVG 可解析且命名组/图层齐全、PNG 非空白、PDF 文件头有效、图例与数据编码齐全。

## 8. 不确定性与材料缺口

- MYC 对 EGFR 的反馈上调在原文献中为推断（paper.md#L19）。

## 9. 版本与文件

- {"what": "entity/compartment/interaction extraction", "how": "extract_mechanism.py candidates + manual confirmation against paper.md"}
- {"what": "gene/protein naming", "how": "MYC 为基因（斜体），EGFR 为 human 受体，p-ERK 与胞质 ERK 区分"}
- {"what": "data encoding", "how": "log2FC from paper.md#L22 (synthetic)"}
- 生成器：mechanism-pathway-diagram/1.0
- 文件路径与 sha256 见 `result.json` 的 `files`。
