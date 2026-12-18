# 交付前自检清单（机制图）

对应题面：实体/命名规范、相互作用与调控语义、通路方向与拓扑布局、图例与数据编码、
可编辑源文件与导出；以及每元素来源/版本可核验。

## A. 实体与命名

- [ ] 每个实体能在材料或权威命名（`id_source`）里找到；`source`+`evidence` 回读 PASS。
- [ ] 基因斜体符号（`MYC`/`TP53`）与蛋白正体名称（`p-ERK`/`p53 protein`）没有混用；
      复合物/家族/物种前缀写清；同义名/旧名进 `aliases`。
- [ ] 实体 `label` 全图唯一；同名不同物种/基因蛋白已区分。
- [ ] `entity_type` 正确（ligand/receptor/protein/gene/complex/family/metabolite/
      cell_type/organelle）。
- [ ] 跨膜受体在 `membrane` 区室且 `membrane_spanning: true`；胞外配体在胞外、核内
      转录因子在核内；没有「受体画在膜内/核蛋白画在胞质」的错位。

## B. 相互作用与方向

- [ ] 每条边的起点→终点与原文一致；「X 抑制 Y」不是 Y→X。
- [ ] 关系类型正确：激活→箭头、抑制→T 形端、磷酸化→P 标记、泛素化→Ub 标记、
      结合→双向、募集/转运/表达/降解/反馈各自 kind 正确。
- [ ] 材料只说「调控」未说激活/抑制时不猜；缺口/推断进 `uncertainties` 并标
      `evidence_level`。
- [ ] 推断/弱证据标 `inferred`/`weak`（点线/虚线并在图例出现）；没有把推断画成已证实。
- [ ] 反馈环路（如 ERK→DUSP6→ERK、MYC→EGFR）回到正确实体；`transport` 跨区室。
- [ ] 数值（log2FC、表达量、置信度、p 值）逐字来自材料，没改数字/单位。

## C. 图例与数据编码

- [ ] 图例覆盖所有用到的实体类型与相互作用类型；每种图例的图形/端点/线型/颜色与图面
      一致；基因图例体现斜体、抑制图例体现 T 形端。
- [ ] 证据等级图例项（strong/moderate/weak/inferred）与图面线型一致。
- [ ] `data_encoding` 的通道/映射/单位/范围与图面实际颜色/大小一致；数值有来源。

## D. 版面与图稿质量

- [ ] 区室自上而下顺序正确（portrait）；带内实体左→右顺序与通路方向一致。
- [ ] 打开 PNG 目视检查：无实体重叠（或仅可接受的贴近）、无标签压住别的标签、无边穿过
      节点文字、无元素溢出画布。
- [ ] 文本换行完整，不截断、不缺字；中文/英文/上下标可读。
- [ ] 不能目视时在 `changes.md` 写明「未做人工目视验证」，并用 layout_report 对账。

## E. 交付物

- [ ] `diagram.svg`：可解析；含 `layer-compartments/interactions/entities/legend/
      annotations` 与 `entity-<id>`/`interaction-<id>` 命名组（数量=canonical）；
      `<metadata>` 有来源清单；文本可编辑（基因带 `font-style="italic"`）。
- [ ] `diagram.png`：真 PNG、非空白、≥300px（实际 ≥1500px 或 2×）、尺寸合理。
- [ ] `diagram.pdf`：`%PDF-` 头、≥1 页、可打开；写明矢量/300dpi 光栅。
- [ ] `changes.md`：区室/实体/相互作用表、图例、编码、版面/导出参数、字体、校验、
      不确定性、人工确认与版本齐全。
- [ ] `content_map.json` + `compliance_checks.json` 已写出且与 `result.json` 一致。
- [ ] `result.json`：`case_id`、`status`、契约全部字段（含 `editable_source`、
      `export_artifact`、`content_map`、`compliance_checks`、`exceptions`）、`files`
      sha256 齐全；`finalize.py RESULT: PASS`。

## F. 诚实与边界

- [ ] 字体缺失/无栅格器/无 PDF 转换器/材料无文本层/推断与矛盾都写进
      `changes.md` 与 `result.json.exceptions`。
- [ ] 合成示例/自检输出不冒充正式案例；没有编造平台分数或评测结论。
- [ ] 没有用预置机制图答案代替实际读取材料。

## 一键复查

```bash
python3 /skills/weekly-skill/scripts/validate_mechanism.py \
  --canonical /app/work/canonical.json --input /input --work /app/work
python3 /skills/weekly-skill/scripts/finalize.py \
  --input /input --work /app/work --output /app/output
```
