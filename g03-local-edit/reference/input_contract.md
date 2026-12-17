# 运行时输入输出约定（G03｜局部修改与连续版本保护）

> 以 `/input/case.json` 的实际字段为准。

## 输入

| 位置 | 内容 | 用途 |
|---|---|---|
| `/input/case.json` | `case_id` / `input_files[]` / `output_contract` / `output_root` | 交付契约（必读） |
| `/input/task.md` | 本轮改哪里、怎么改、保护范围、用哪个底图版本 | **决定底图与编辑范围** |
| `/input/versions.json` | 版本标签 ↔ 图片文件（可能含 sha256 / 版本链 / 本轮底图） | 版本选择依据 |
| `/input/current.png`、`/input/reference.png` 等 | 候选底图/参考图/历史版本 | 用 `resolve_versions.py` 选基图 |
| `/input/capability_scope.json` | 能力边界、允许修改的类型 | 判断是否允许重绘/替换 |
| `/input/*.png` 其他资产 | 替换素材（贴图/徽标等） | `paste` / `replace_region` 的 `asset` |

## 输出（以 `output_contract` 为准）

```json
{
  "figure":     {"type": "path", "required": true, "value": "figure.png"},
  "comparison": {"type": "path", "required": true, "value": "before_after.png"},
  "changes":    {"type": "path", "required": true, "value": "changes.md"}
}
```

- `/app/output/figure.png`：本轮修改后的图稿（与底图**同尺寸**，RGB PNG）。
- `/app/output/before_after.png`：修改前后对照（左前右后，同尺度，带标签）。
- `/app/output/changes.md`：修改记录（底图版本/选版依据/修改项/保护范围/对照/自检/限制）。
- `/app/output/result.json`：`case_id` + 契约字段（相对路径）+ `absolute_paths` + checks。

## 限制

- Skill 文本资源 ≤50 文件 / 单文件 ≤500 KB / 总 ≤2 MB；运行产物可为二进制。
- 运行预算 64 次模型请求 / 900 s / 单次响应 ≤16384 tokens。
- 结果必须真实：不得编造运行状态、来源、未做过的检查；不得凭空恢复原图没有的实验细节。
