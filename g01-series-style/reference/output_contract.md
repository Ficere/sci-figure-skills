# 输入/输出契约与 result.json 映射

## 输入（/input）

| 文件 | 作用 | 谁读 |
|---|---|---|
| `case.json` | `case_id`、`task_instruction`、`output_contract`；可能含 `figures`/`assets`/`style`/`assets_map`/`terms` 路径提示 | `read_case.py` |
| `task.md` | 题面（交付要求、能力边界） | 人工通读 |
| `series_*.svg`（或 `figure_*.svg`） | 待统一风格的系列图稿（**必须保留**其标签/位置/方向） | inventory/apply |
| `style.json`（或 `*style*.json`） | 参考样式：palette/colors、fonts/family/sizes、stroke/line width、background、其它 token | `style_profile.py` |
| `assets_map.json` | 对象→素材（→目标图/数量/位置） | `assets.py` |
| `sample_tube.svg` 等 | 素材/图标文件（允许放在 `assets/`、`icons/` 等子目录） | assets/apply |
| `terms.csv`（或 `*term*.csv`、`glossary*.csv`） | 术语规范：variant→canonical，或 glossary | apply/finalize |

`read_case.py` 的识别顺序：`case.json` 里的键（`figures`/`assets`/`style`/`assets_map`/`terms`）→
文件名规则（`style*.json`、`*asset*map*.json`、`*term*.csv`）→ 目录规则（`assets/`、`icons/` 下的
SVG 是素材）→ `assets_map` 引用的 SVG 是素材 → 其余 SVG 是图稿（优先 `series_*`/`figure_*`/
`fig_*`）。所有列表都可在 `work/case_overrides.json` 覆盖：

```json
{"figures": ["inputs/series/series_a.svg", "inputs/series/series_b.svg"],
 "assets": ["inputs/series/sample_tube.svg"],
 "style": "inputs/series/style.json",
 "assets_map": "inputs/series/assets_map.json",
 "terms": "inputs/series/terms.csv"}
```

## 输出（/app/output）

见 SKILL.md「输出契约」。固定命名：

- 每图：`<图名去扩展名>.svg` 与 `<图名>.png`（图名沿用输入文件 basename，如 `series_a`）。
- `style_config.json`、`asset_mapping.json`、`terminology.json`、`figure_manifest.json`、
  `change_log.json`、`audit_report.md`、`validation.json`、`result.json`。
- 复用新增/替换图稿：`<新图名>.svg`、`<新图名>.png`、`upsert_log.json`，并在
  `figure_manifest.json` 追加条目。

## result.json

```json
{
  "case_id": "SYN-G01-01",
  "status": "ok",
  "figures": ["series_a.svg", "series_a.png", "series_b.svg", "series_b.png"],
  "style_config": "style_config.json",
  "asset_mapping": "asset_mapping.json",
  "change_log": "change_log.json",
  "summary": {"figures": [...], "outputs": [...], "style": {...}, "terms_mode": "replace",
              "assets": [{"object": "...", "asset": "...", "satisfied": true, "count": 2}],
              "previews": {"series_a": "builtin-pillow"}, "validation": "PASS"},
  "deliverables": {"series_a.svg": "...", "style_config.json": "..."},
  "files": ["..."],
  "output_contract": {"case_id": "...", "figures": "...", "...": "..."},
  "contract_field_map": {"figures": "figure files list", "style_config": "style_config.json"},
  "figure_manifest": [{"figure": "series_a", "output_svg": "series_a.svg", ...}],
  "sources": {"input_figures": [{"path": "...", "sha256": "..."}], "style_sha256": "..."},
  "uncertainty": {"warnings": [], "limitations": ["..."], "unresolved": []},
  "validation": {"status": "PASS", "violations": [], "warnings": []},
  "self_check": {"commands": ["..."], "validated_outputs_sha256": {"series_a": "..."}}
}
```

合同字段映射规则（`finalize.py`）：`case_id` 原样；键名含 `figure/image/svg/png/output/deliverable/
file` → 图稿文件列表；含 `style/theme/config` → `style_config.json`；含 `asset/material/icon/map` →
`asset_mapping.json`；含 `terminolog/term/glossary` → `terminology.json`；含 `change/log/manifest` →
`figure_manifest.json`；含 `validation/audit/check/quality` → `audit_report.md`；其余 →
`figure_manifest.json`。**任何键都可用 `work/attachments.json` 覆盖**：
`{"合同字段名": "自定义值或相对路径"}`。

约定：合同字段值用 `/app/output` 下的相对路径（或相对路径列表），绝对路径放在额外字段；
不把绝对路径塞进合同字段。`status`：全部校验通过为 `ok`；有预警仍可 `ok`；缺 PNG 或有未解决
项时可写 `ok_with_notes`/`partial` 并在 `uncertainty` 说明（由脚本按实际状态给出）。
