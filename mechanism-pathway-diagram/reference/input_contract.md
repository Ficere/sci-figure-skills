# 输入 / 输出契约（机制图）

## 运行时位置

| 路径 | 内容 |
|---|---|
| `/input/case.json` | `case_id`、任务说明、`output_contract`、可能的内嵌材料清单 |
| `/input/task.md` | 案例任务（完整读） |
| `/input/**` | 材料：论文/机制描述（md/txt/pdf/docx）、图注、数据表、参考图 |
| `/input/artifacts/figure-workorder.json` 等 | 若存在，`read_case.py` 自动读取记录（`workorder_path`/`workorder`）；其 `output_contract`/`required_outputs` 在 case 未给契约时兜底 |
| `/app/work` | 中间产物（`canonical.json`、`extracted.json`、校验/版面/环境报告…） |
| `/app/output` | 最终交付 |
| `/skills/weekly-skill` | 本 Skill 挂载点 |

## 两种契约形态

**A. 文件路径映射**（字段 → 文件名）：

```json
{"editable_source": {"value": "diagram.svg", "required": true},
 "export_png": {"value": "diagram.png", "required": true},
 "record": {"value": "changes.md", "required": true}}
```

`finalize.py` 把 `diagram.svg/png/pdf/changes.md` 复制成要求的文件名并在 `result.json`
回填每个字段（相对路径）。

**B. 结果字段名列表 / 字段→说明**（本族常见）：

```json
{"case_id": "SYN-FIGURE", "kind": "public-synthetic-interface-only",
 "output_contract": ["case_id", "status", "editable_source", "export_artifact",
                     "content_map", "compliance_checks", "exceptions"],
 "runtime_files": "Actual source plus artifacts/figure-workorder.json and data when relevant"}
```

`finalize.py` 自动填充：

| 字段 | 值 |
|---|---|
| `case_id` / `status` | 保留输入 case_id；`completed` 或 `partial` |
| `editable_source` | `diagram.svg`（或契约要求的 SVG 文件名） |
| `export_artifact` | `diagram.png`（另给 `export_artifacts: ["diagram.png","diagram.pdf"]`） |
| `content_map` | 对象：区室/实体/相互作用（含来源+摘录+类型+区室+证据等级）/图例/编码；同样写成 `content_map.json` |
| `compliance_checks` | 对象：SVG/PNG/PDF/图层/命名组/metadata/校验/引用/图例/编码/跨膜实体/斜体基因/证据等级；同样写成 `compliance_checks.json` |
| `exceptions` | 列表：`uncertainties` + limitations + 门禁问题 |
| 其他字段 | `editable_source`/`export_artifact`/`content_map`/`compliance_checks`/`exceptions`/`sources`/`files`/`absolute_paths` 按语义映射；未知字段写 `null` 并列 `unmapped_result_fields` |

`output_contract` 也可以是字段→说明的字典（如 `{"deliverable": "可编辑的目标文稿"}`）：
字符串有已知扩展名且无空格/中文 → 文件；否则 → 结果字段（说明写进 `contract.json`）。

## result.json（机制图）

```json
{
  "case_id": "DY-MECH-01",
  "status": "completed",
  "output_root": "/app/output",
  "editable_source": "diagram.svg",
  "export_artifact": "diagram.png",
  "export_artifacts": ["diagram.png", "diagram.pdf"],
  "content_map": {"path": "content_map.json", "compartments": [], "entities": [],
                  "interactions": [], "legend": [], "data_encoding": []},
  "compliance_checks": {"svg_parses": true, "svg_layers": [], "png_valid": true,
                        "pdf_valid": true, "validation_ok": true,
                        "citations_checked": 25, "legend_count": 15,
                        "membrane_spanning_entities": ["EGFR"],
                        "gene_entities_italic": ["MYC"],
                        "evidence_levels": ["inferred", "moderate", "strong"]},
  "exceptions": ["…uncertainty…", "…limitation…"],
  "checks": {"svg": {}, "png": {}, "pdf": {}, "compliance": {}},
  "validation_ok": true,
  "sources": ["paper.md#L4", "…"],
  "uncertainties": ["…"],
  "diagram": {"type": "mechanism", "orientation": "portrait",
              "canvas_px": [1730, 1135], "entity_count": 12,
              "interaction_count": 13, "compartment_count": 4, "pdf_vector": false},
  "files": {"diagram.svg": {"bytes": 0, "sha256": "…"}, "…": {}},
  "limitations": ""
}
```

## 交付文件

| 文件 | 说明 |
|---|---|
| `diagram.svg` | **可编辑源**：分层、命名组、内嵌 metadata（区室/实体/相互作用/来源） |
| `diagram.png` | 同一绘制指令渲染的位图（≥1500px 或 2×） |
| `diagram.pdf` | 矢量（有转换器时）或 300dpi 光栅 PDF |
| `changes.md` | 来源与修改记录：区室/实体/相互作用表、图例、编码、版面与导出、校验、不确定性、版本 |
| `content_map.json` | 实体/相互作用 → 来源+摘录+类型+区室的机器可读映射 |
| `compliance_checks.json` | 合规/格式检查汇总 |
| `result.json` | 契约全部字段 + 检查 + 文件 sha256 |

## 引用格式

`相对 /input 的路径#L行号`（`paper.md#L16`、`fig1.md#L3-L7`）。`evidence` 为原文摘录
（可 `...` 连接跨行），不要改写；材料确实缺失用 `source: "unspecified"` +
`uncertainties`，绝不编造引用。
