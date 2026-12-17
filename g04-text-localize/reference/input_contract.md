# 运行时输入输出约定（G04｜文字修正与中英双语排版）

> 以 `/input/case.json` 的实际字段为准。

## 输入

| 位置 | 内容 | 用途 |
|---|---|---|
| `/input/case.json` | `case_id` / `input_files[]` / `output_contract` / `output_root` | 交付契约（必读） |
| `/input/task.md` | 哪些标签改、改成什么、目标语言版本、位置或对象说明 | **本轮编辑清单的来源** |
| `/input/original.png` | 原始图稿 | 定位文字 bbox、读取旧文字/原配色 |
| `/input/terms.json`（若有） | 已确认的中英对照词表 / 术语映射 | 新文字逐字来源（不要自行翻译） |
| `/input/font_rules.json` | 字体/字号/行距/语言排版规则（可能含 `min_font_size`、`line_spacing`、字体族） | 字号与字体选择 |
| `/input/capability_scope.json` | 能力边界 | 判断允许改哪些文字 |

## 输出（以 `output_contract` 为准）

```json
{
  "figure":       {"type": "path", "required": true, "value": "figure.png"},
  "labels_check": {"type": "path", "required": true, "value": "labels_check.json"}
}
```

- `/app/output/figure.png`：文字修正/双语排版后的图稿（与原图**同尺寸**，RGB PNG）。
- `/app/output/labels_check.json`：标签核对结果（每条的 old/new/bbox/字号/换行/是否 fit/
  是否与期望文本一致/状态），以及语言版本、改动像素、保护检查。
- `/app/output/result.json`：`case_id` + 契约字段（相对路径）+ `absolute_paths` + checks。

## labels_check.json 结构（本 Skill 生成）

```json
{
  "case_id": "G04-R01",
  "language": "bilingual",
  "source": {"image": "figure.png", "base_image_sha256": "...",
             "terms": {"present": true, "keys": [...], "entries": 12},
             "font_rules": {...}},
  "summary": {"labels_total": 3, "labels_changed": 3, "labels_verified": 3,
              "labels_fit_bbox": 3, "unchanged_labels_checked": 1,
              "changed_pixels": 12345, "size_preserved": true},
  "items": [
    {"id": "L1", "old": "MAPs", "new": "MMPs", "language": "en",
     "bbox": [230, 215, 370, 285], "font": "/path/font.ttf", "font_size": 32,
     "lines": ["MMPs"], "fits_bbox": true, "text_matches_expected": true,
     "status": "changed", "verified": true, "changed_pixels": 900}
  ],
  "unchanged_labels_checked": [{"text": "Do not touch", "verified": true}],
  "checks": {"outside_items_changed_pixels": 0, "protected_changed_pixels": 0,
             "size_preserved": true, "changed_pixels": 12345,
             "changed_bbox": [...], "errors": []},
  "notes": "...", "limitations": ""
}
```

## 限制

- Skill 文本资源 ≤50 文件 / 单文件 ≤500 KB / 总 ≤2 MB；运行产物可为二进制。
- 运行预算 64 次模型请求 / 900 s / 单次响应 ≤16384 tokens。
- 结果必须真实：不得编造运行状态或未做过的检查。
