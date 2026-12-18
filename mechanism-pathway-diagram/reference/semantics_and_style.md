# 机制语义、图元与版面规则

## 实体图元（entity_type）

| 类型 | 图形 | 默认填充/描边 | 说明 |
|---|---|---|---|
| `ligand` | 圆角框 + 顶部色条 | `#EEF6FF` / `#3B82C4` | 配体/细胞因子/激素 |
| `receptor` | 圆角框（3px 粗边）+ TM 短棒 | `#E6F1FD` / `#1D5FA8` | 受体；`membrane_spanning` 显示「跨膜 TM」 |
| `protein` | 圆角框 | `#EFF7EE` / `#4C8A45` | 蛋白/激酶/磷酸酶/转录因子 |
| `gene` | 圆角框 + **斜体**名称 | `#F3EEFD` / `#7C3AED` | 基因符号；斜体（SVG `font-style="italic"`，PNG 用 italic 字体） |
| `complex` | 圆角框 + 内层双线 | `#FDF3E3` / `#B4762A` | 复合物（成员写 sublabel） |
| `family` | **虚线**圆角框 | `#F5F5F7` / `#64748B` | 家族（成员写 sublabel） |
| `metabolite` | 椭圆 | `#FDF0E6` / `#B45309` | 代谢物/第二信使 |
| `cell_type` | 椭圆 | `#EAF6F6` / `#0F766E` | 细胞类型 |
| `organelle` | 椭圆 | `#FBF0F6` / `#BE3C8A` | 细胞器 |
| `other` | 圆角框 | `#F5F5F5` / `#666666` | 兜底 |

每个实体框内自上而下：名称（换行/缩字号不删字）→ `sublabel` → 徽标行（物种/ID/
跨膜 TM/数值，最多 2 行）。

## 相互作用（interaction kind）

| kind | 默认端点/线型 | 颜色 | 语义 |
|---|---|---|---|
| `activation` | 实线箭头 | `#1F7A3D` 绿 | 激活/促进/诱导 |
| `inhibition` | **T 形端**（`inhibit`） | `#B91C1C` 红 | 抑制/阻断/负调控 |
| `phosphorylation` | 实线箭头 + 目标端 **P** 圆标 | `#1D4ED8` 蓝 | 磷酸化 |
| `ubiquitination` | 实线箭头 + 目标端 **Ub** 圆标 | `#7C3AED` 紫 | 泛素化 |
| `binding` | **双向箭头**（`both`） | `#0F766E` 青 | 结合/互作 |
| `recruitment` | 实线箭头 | `#0E7490` 青 | 募集/招募 |
| `transport` | 实线箭头 | `#B45309` 橙 | 转运/易位（应跨区室） |
| `expression` | 虚线箭头 | `#6D28D9` 紫 | 表达/转录调控 |
| `degradation` | 虚线箭头 | `#6B7280` 灰 | 降解 |
| `feedback` | 虚线箭头 | `#9333EA` 紫 | 反馈/负反馈 |
| `other` | 实线箭头 | `#444444` | 其他 |

**证据等级对线型的覆盖**（未显式给 `style` 时）：`weak` → 虚线；`inferred` → 点线
（SVG `stroke-dasharray="3 6"`，Pillow 短划）；`strong`/`moderate`/`reported` → 按 kind
默认。图例自动追加「证据等级: strong/moderate/weak/inferred」样例。

## 区室与版面

- `portrait`：区室横行自上而下（`extracellular` → `membrane` → `cytoplasm` → `nucleus`
  → 其他），每行内实体左→右按 `entities` 顺序；`landscape`：区室竖列左→右，实体上→下。
- 区室带：底色按 kind（胞外 `#F8FAFC`、膜 `#FFF7E6`、胞质 `#F1F8F1`、核 `#F3F1FB`、
  细胞外基质 `#F7F4EF`、细胞器 `#FBF2F7`），膜区室有淡黄虚线双层提示；带标题在左上。
- 实体在带内垂直/水平居中；同带实体间隔 60px；带内宽度自适应（标签换行/缩字号）。
- 连线：
  - 同区室相邻实体：沿行直连（反向则从另一端进入）；
  - 同区室不相邻：从目标下侧/右侧绕行带下通道；
  - 相邻区室：穿过两带之间的间隙（4 点折线）；
  - 跨多区室：从源高侧出发→间隙→侧专用通道→目标带间隙→目标低侧；
  - 自环：节点下方小回环。
  - 每条边独占 lane（同带 lane 9px，侧 lane 10px），正交折线，去重相邻重复点。
- 标签放在最长且沿排列方向的线段旁（横线在上方/竖线在右侧），按线段长度自动缩字号，
  放不下时不画（语义由图例与端点表达），白底避免压线。
- 画布：边距 64、标题区 104、带标题 30、带内边距 14、带间距 `34+10×该带 lane 数`；
  宽 <1500px 时 2× 输出。
- 标题在左上（big fit，最多 2 行）；副标题在下一行；图例在底部（实体/边/证据等级/编码
  自动换行）；脚注（annotations + 待确认 + 来源列表）在最底。

## SVG 结构（可编辑性）

- `<metadata id="diagram-provenance">`：generator、case_id、区室、实体（id/label/类型/
  区室/物种/跨膜/来源/摘录）、相互作用（id/起止/kind/style/证据等级/标签/来源）、
  provenance。
- 图层：`layer-compartments` → `layer-interactions` → `layer-entities` →
  `layer-legend` → `layer-annotations`。
- 分组：`compartment-<id>`、`entity-<id>`（`data-entity-type`、`data-compartment`、
  `data-source`、`data-evidence`、`data-species`、`data-membrane-spanning`）、
  `interaction-<id>`（`data-source`、`data-target`、`data-kind`、`data-style`、
  `data-evidence-level`、`data-source-ref`）。
- 文本为真实 `<text>`（基因 `font-style="italic"`），字体回退列表：Noto Sans CJK SC,
  Source Han Sans SC, DejaVu Sans, Arial, sans-serif。

## 字体

- 主字体探测：Noto Sans CJK / Source Han Sans / Noto Sans SC / Droid Sans Fallback /
  文泉驿 / Arial Unicode / STHeiti / 微软雅黑 / 苹方 / DejaVu；可用
  `SCI_FIG_CJK_FONT`、`SCI_FIG_CJK_FONT_BOLD`。
- 斜体：优先同目录 Italic 变体、`Arial Italic.ttf`、`DejaVuSans-Oblique.ttf`；找不到时
  PNG 用正体、SVG 保留 `font-style="italic"`（`changes.md` 如实记录）。
