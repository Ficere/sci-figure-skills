# examples — 合成自检样例（不是正式案例结果）

这些文件由 `scripts/selfcheck.py` 使用，用来复现完整流水线；**全部为虚构的合成样例**，
不代表平台隐藏案例，也不能当作正式提交的答案。

## synthetic_case/

| 文件 | 说明 |
|---|---|
| `apparatus.md` | 合成装置清单与装配说明（V1→P1→M1→R1→D1→C1→W1，含合成「通量评分」行） |
| `route.md` | 合成技术路线（4 阶段 + 阶段依赖 + 气密性判定 + 回收率回流） |
| `task.md` | 合成任务说明 |
| `case_apparatus.json` | 装置图案例：`case_id` + `output_contract`（diagram.svg/png/pdf、changes.md、result.json） |
| `case_route.json` | 路线图案例（同上契约） |
| `canonical_apparatus.json` | 装置图的 canonical（7 节点 / 6 边 / 3 分区 / 节点大小编码） |
| `canonical_route.json` | 路线图的 canonical（10 节点 / 11 边 / 4 阶段 / feedback 回路） |

重跑：

```bash
python3 scripts/selfcheck.py --work /tmp/apparatus_route_selfcheck --export-examples
```

自检会为每个样例生成 `input/`、`work/`、`output/`，并额外跑一个「结果字段列表契约」
样例（`output_contract: [case_id, status, editable_source, export_artifact,
content_map, compliance_checks, exceptions]`，验证 content_map/compliance_checks/
exceptions 以及 content_map.json、compliance_checks.json 两个文件），再跑 7 个反例
门禁（摘录不符、缺来源、空图例、悬空边、未知编码键、倒流边未标 feedback、环无 feedback）。

## example_output/apparatus/

| 文件 | 说明 |
|---|---|
| `diagram.svg` | 可编辑分层源文件（`layer-*` + `node-*`/`edge-*` 命名组 + metadata） |
| `diagram.png` | 2× 渲染位图（landscape 7 节点） |
| `diagram.pdf` | PDF（本机无矢量转换器时为 300dpi 光栅；有则矢量） |
| `changes.md` | 来源与修改记录（实体/边表、图例、编码、版面、校验、不确定性） |
| `result.json` | 结构化结果 + 门禁检查 + 文件 sha256 |
| `content_map.json` | 节点/边 → 来源+摘录+类型+分区 的机器可读映射 |
| `compliance_checks.json` | 格式/合规检查汇总 |
| `canonical.json` / `validation_report.json` | 本次运行用的内容模型与校验报告 |

## example_output/route/

同上，`route` 为 portrait 技术路线图（10 节点 / 11 边 / 4 阶段 + 回流回路）。

> 这些输出是**示意输出**，用于展示接口与完整使用流程，不冒充正式案例结果。
