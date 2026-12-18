# 输入 / 输出契约与命名约定

## 运行时位置（以平台为准）

| 路径 | 内容 |
|---|---|
| `/input/case.json` | 案例元数据：`case_id`、任务说明、`output_contract`、可能内嵌材料清单 |
| `/input/task.md` | 案例任务说明（完整读） |
| `/input/**` | 材料：装置清单/装配说明/工艺/技术路线/数据表/图/PDF/DOCX… 任意子目录 |
| `/app/work` | 中间产物（可写） |
| `/app/output` | 最终交付（可写） |
| `/skills/weekly-skill` | 本 Skill 挂载点 |
| `environment/resources.yaml` | 平台声明的预装工具/资源（存在则先读） |

## 输出契约解析

`read_case.py` 读取 `case.json` 的 `output_contract`（也兼容 `outputs` /
`required_outputs`），归一为：

```json
{"editable_source": {"value": "diagram.svg", "required": true},
 "export_png": {"value": "diagram.png", "required": true},
 "export_pdf": {"value": "diagram.pdf", "required": true},
 "record": {"value": "changes.md", "required": true},
 "result": {"value": "result.json", "required": true}}
```

支持形态：`{field: "file"}`、`{field: {value|path|file|name, required, description}}`、
列表 `[{"field": "...", "value": "..."}]`、嵌套 `{group: {file: {...}}}`。

`finalize.py` 按字段名/文件名推断类型（`svg` / `png` / `pdf` / `md` / `json` / `other`），
把默认产物（`diagram.svg`/`diagram.png`/`diagram.pdf`/`changes.md`）复制成契约要求的
文件名；契约没声明时使用默认五个文件。`result.json` 回填契约的每个字段（相对路径）+
`absolute_paths`。

契约字段名不看文件名也能识别：含 `svg`/`png`/`pdf`/`figure`/`image`/`note`/`change`/
`record`/`log`/`json` 的字段名会按对应类型映射。无法识别的字段（`other`）不复制文件，
但如果 `required` 且指向一个不存在的路径，`finalize` 会 FAIL 并打印该字段——此时手动把
对应产物复制成该文件名后重跑 `finalize`（或把 `--spec`/`changes_spec.json` 写清）。

### 另一种形态：结果字段列表 / 字段→说明

本族运行时也可能只给**结果字段名**（没有文件路径），例如

```json
{"case_id": "SYN-FIGURE", "kind": "public-synthetic-interface-only",
 "output_contract": ["case_id", "status", "editable_source", "export_artifact",
                     "content_map", "compliance_checks", "exceptions"],
 "runtime_files": "Actual source plus artifacts/figure-workorder.json and data when relevant"}
```

或字段→要求的字典（如 `{"deliverable": "可编辑的目标文稿", "preserved_facts": "…"}`）。
`core.parse_contract` 的判定：字符串像文件名（有已知扩展名、无空格/中文）→ 文件交付；
否则 → 结果字段。`finalize.py` 对结果字段取值：`editable_source`→`diagram.svg`、
`export_artifact`→`diagram.png`、`content_map`→实体/边/来源对象、`compliance_checks`→
检查对象、`exceptions`→不确定性+限制列表；未知字段写 `null` 并列入
`unmapped_result_fields`。若存在 `*workorder*.json`，`read_case.py` 会读取并记录
（`workorder_path`/`workorder`），其 `output_contract`/`required_outputs` 在 case 未给出
契约时作为兜底。

## result.json

```json
{
  "case_id": "…",
  "status": "completed | partial | failed",
  "output_root": "/app/output",
  "absolute_paths": {"editable_source": "/app/output/diagram.svg", …},
  "editable_source": "diagram.svg",
  "export_png": "diagram.png",
  "export_pdf": "diagram.pdf",
  "record": "changes.md",
  "result": "result.json",
  "checks": {
    "svg": {"is_svg": true, "node_groups": 7, "edge_groups": 6,
            "layers": ["layer-…"], "has_metadata": true, "node_count_ok": true},
    "png": {"is_png": true, "size": [2292, 1512], "not_blank": true,
            "orientation": "landscape", "orientation_ok": true},
    "pdf": {"is_pdf": true, "bytes": 12345, "pages": 1}
  },
  "validation_ok": true,
  "sources": ["apparatus.md#L4", "…"],
  "uncertainties": ["…"],
  "diagram": {"type": "apparatus", "orientation": "landscape", "canvas_px": [1146, 756],
              "node_count": 7, "edge_count": 6, "zone_count": 3, "legend_count": 5,
              "pdf_vector": false},
  "files": {"diagram.svg": {"bytes": 12345, "sha256": "…"}, "…": {}},
  "limitations": "…"
}
```

`status` 由门禁结果决定：全部必需产物齐备且检查通过 → `completed`；否则 `partial`（仍
保留已产出的文件）；无法解析输入 → `failed`。不写假分数；平台分数不在本文件里。

## 交付文件默认名

| 文件 | 说明 |
|---|---|
| `diagram.svg` | **可编辑源文件**：分层、命名组、内嵌 metadata（实体/边/来源） |
| `diagram.png` | 由同一绘制指令渲染的位图（≥1500px 或 2×），供直接查看/插入 |
| `diagram.pdf` | 矢量（有转换器时）或 300dpi 光栅 PDF |
| `changes.md` | 来源与修改记录：实体/边表、图例、编码、版面与导出参数、校验结果、不确定性、版本 |
| `result.json` | 结构化结果 + 门禁检查 + 文件 sha256 |

## 引用格式

`文件相对 /input 的路径#L行号`，如 `apparatus.md#L12`、`protocol.docx#L7-L9`、
`route.md#L20`。证据摘录用原文片段（可 `...` 连接两段），不要改写。
