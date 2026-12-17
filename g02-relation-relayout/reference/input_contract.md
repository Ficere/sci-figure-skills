# 运行时输入输出约定（G02）

> 以运行时 `/input/case.json` 的实际字段为准；本文件只是读法说明，不能替代它。

## 输入

| 位置 | 内容 | 用途 |
|---|---|---|
| `/input/case.json` | `case_id` / `topic_id` / `title` / `input_files[]` / `output_contract` / `output_root` | 交付契约（必读） |
| `/input/task.md` | 本案例的自然语言要求、目标版面、允许修改的范围 | 决定 `layout.orientation`、保留项 |
| `/input/original.png` | 原始关系图（横版或竖版） | 核对节点标签、原图配色与未被 JSON 覆盖的内容 |
| `/input/relations.json` | 正确的节点与关系清单（起止、方向、含义） | **唯一的科学关系来源** |
| `/input/capability_scope.json` | 能力边界与允许修改范围 | 判断是否允许重排版、哪些内容不可动 |
| `/input/*.json` 其他文件 | 可能存在的样式/版式补充 | 逐文件读一遍 |

`input_files[].sha256` 与磁盘文件一致时才算有效输入；`read_case.py` 会记录 `sha_ok`。

## 输出（以 `output_contract` 为准）

```json
{
  "figure":  {"type": "path", "required": true, "value": "figure.png"},
  "changes": {"type": "path", "required": true, "value": "changes.md"}
}
```

- `/app/output/figure.png`：实际修改后的关系图（PNG，RGB，建议 ≥ 1200 px 短边）。
- `/app/output/changes.md`：必要的修改说明（节点/关系/箭头/版面/自检）。
- `/app/output/result.json`：元数据。必须包含 `case_id` 和 `output_contract` 的每个字段；字段值用契约里的相对路径（`figure.png`、`changes.md`），绝对路径放在 `absolute_paths` 里。

`result.json` 示例：

```json
{
  "case_id": "G02-R01",
  "status": "completed",
  "figure": "figure.png",
  "changes": "changes.md",
  "absolute_paths": {"figure": "/app/output/figure.png", "changes": "/app/output/changes.md"}
}
```

额外键只是元数据，不要用额外键替换契约字段。

## 限制

- Skill 文本资源：≤ 50 个 UTF-8 文件、单文件 ≤ 500 KB、总计 ≤ 2 MB。
- 运行预算：64 次模型请求 / 900 s / 单次响应 ≤ 16384 tokens。
- 提交包只收文本文件（png/pdf/docx 等不入包）；运行产物不受此限。
- 结果必须真实：不得编造运行状态、来源或未做过的检查。
