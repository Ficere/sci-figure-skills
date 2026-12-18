# examples — 合成自检样例（不是正式案例结果）

`scripts/selfcheck.py` 用这些文件复现完整流水线：**全部为虚构的合成样例**，不代表平台
隐藏案例，也不能当成正式提交的答案。

## synthetic_case/

| 文件 | 说明 |
|---|---|
| `paper.md` | 合成 EGFR–MAPK 机制材料（4 区室 / 12 实体 / 13 相互作用 / 推断反馈 / log2FC 表达量） |
| `task.md` | 合成任务说明 |
| `case.json` | 结果字段列表契约：`case_id/status/editable_source/export_artifact/content_map/compliance_checks/exceptions` |
| `canonical.json` | 机制图 canonical（区室/实体/相互作用/图例/编码/来源） |

重跑：

```bash
python3 scripts/selfcheck.py --work /tmp/mechanism_selfcheck --export-examples
```

自检会生成 `input/`、`work/`、`output/`，跑完整链路与 11 个反例门禁（摘录不符、缺来源、
基因/蛋白标签冲突、跨膜实体不在膜区室、悬空边、未知 kind、空图例、未知证据等级、作用
摘录不符、未知编码键、未知 style），并验证确定性、landscape 渲染与结果字段契约。

## example_output/

| 文件 | 说明 |
|---|---|
| `diagram.svg` | 可编辑分层源文件（`layer-*` + `entity-*`/`interaction-*` 命名组 + metadata；基因斜体） |
| `diagram.png` | 渲染位图（1730×1135，4 区室 / 12 实体 / 13 相互作用） |
| `diagram.pdf` | PDF（本机无矢量转换器时为 300dpi 光栅；有则矢量） |
| `changes.md` | 来源与修改记录（区室/实体/作用表、图例、编码、版面、校验、不确定性） |
| `result.json` | 契约全部字段 + 检查 + 文件 sha256 |
| `content_map.json` | 区室/实体/相互作用 → 来源+摘录+类型+区室+证据等级 |
| `compliance_checks.json` | 格式/合规检查汇总（含跨膜实体、斜体基因、证据等级） |
| `canonical.json` / `validation_report.json` | 本次运行的内容模型与校验报告 |

> 这些输出是**示意输出**，仅展示接口与完整流程，不冒充正式案例结果。
