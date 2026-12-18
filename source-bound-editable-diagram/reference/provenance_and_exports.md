# 溯源校验、可编辑源与导出

## 1. 溯源对象（`source`）

每个 entity / relation 必须有：
- 文本型来源：`{"file": "materials/xxx.md", "quote": "原文逐字片段", "line": 可选}`
- 数据型来源（图表）：`{"file": "materials/xxx.csv", "quote": "表头或某行原样"}`（数据本身由 `data_file` 绑定）
- 金标准/任务要求：`{"note": "gold standard: task.md 要求 3；原图 figure03 中的节点 X"}`
- PDF/图片：`{"file": "materials/paper.pdf", "note": "p.2, Fig.1：...", "page": 2}`

校验状态（`validate_canonical.py` → `provenance.json`）：

| 状态 | 含义 | 门禁 |
|---|---|---|
| `verified` | 文本文件内找到 quote（空白归一化后子串匹配；记录实际行号与文件 sha256） | 通过 |
| `note_only` | 只有 `note`/gold standard（如任务要求） | 通过（记录为人工依据） |
| `unverified` | 二进制文件/文本文件但没给 quote | 警告 |
| `quote_mismatch` | quote 不在文件里 | **错误** `E_PROVENANCE_QUOTE` |
| `missing_file` | `file` 解析不到 | **错误** `E_PROVENANCE_FILE` |
| `missing` | 实体/关系完全没有 `source` | **错误** `E_PROVENANCE_MISSING` |

**诚实原则**：不能核实的就标 `note_only`/`unverified`，绝不把 guess 写成 quote；`quote` 必须是原文中可复制
的连续片段（不要省略号、不要改写、不要翻译成英文当 quote）。找不到合适句子时换一句/换文件，或标
`note_only` 并说明原因。

## 2. 可编辑源（SVG）检查

`finalize.py` 校验：
- `<text>` 元素数 ≥3；每个实体都有 `<text data-role="entity-label:<id>">`；图表有 `chart-title:<id>`；
- 每个实体是 `<g id="node-<id>">`，按 `data-layer` 分层（`title/relations/nodes/node-labels/relation-labels/
  legend/charts/chart-labels/source-notes/notes`）；
- `<image>` 数量为 0（禁止位图包装）；
- `<metadata>` 内嵌 canonical sha256、figure_id、skill 版本、色板；
- 字体族写成通用回退链，CJK 字体缺失不会破坏文本内容。

手工微调 SVG 后务必确认：文字仍是 `<text>`（没被 outline）、实体/关系 role 未丢；并且把改动同步回
`canonical.json`（否则再渲染会覆盖）。

## 3. 导出

| 格式 | 方式 | 备注 |
|---|---|---|
| SVG | 内置 SVG writer（无第三方依赖） | 分层、可编辑、可搜索文本 |
| PNG | Pillow 2× 超采样后 LANCZOS 降采样；写 300 dpi 元数据 | 像素尺寸 = 画布尺寸 |
| PDF | 优先 `cairosvg` → `rsvg-convert` → `inkscape`（矢量）；否则 Pillow 栅格 PDF | 记录 `method` 与 `pdf.vector`；栅格 PDF 会带 warning |
| TIFF | Pillow（LZW） | `--formats ...,tiff` |
| EPS | Pillow 栅格 EPS | 备选，记录 note |

常用 CLI：

```bash
python3 scripts/render_diagram.py --canonical /app/work/canonical.json --input /input \
  --outdir /app/output --work /app/work --prefix figure --formats svg,png,pdf --dpi 300 --scale 2
```

- 目标文件名（如 `figure03.svg`）用 `--prefix figure03`。
- 画布尺寸 = `layout.width` × 计算高度；`orientation` 强制匹配（脚本会在必要时扩宽/扩高）。
- 打印/期刊参数：300 dpi 元数据、白色背景、字体回退链（含 Noto Sans CJK）、线宽 ≥2.6px、字号 ≥13px
  （主标签 18–24px）。若期刊要求特定字号/线宽/色板，改 `layout.palette` 与 `reference` 说明即可。

## 4. `result.json`

必含 `case_id` + `output_contract` 每个字段；本 Skill 还写入 `deliverables`（相对名）、`absolute_paths`、
`figures`、`checks`（gate / svg_editable / png 统计 / pdf 矢量位）、`legend_mapping`、`sources`（每元素溯源状态）、
`uncertainty`、`change_records`、`warnings`、`errors`。`status` = `completed`（门禁 PASS）或 `incomplete`
（有错误，如实标注，不冒充完成）。

## 5. 降级与失败

- 无 Pillow：只有 SVG；`result.json` 标 `partial` 并说明，不伪造 PNG/PDF。
- 无 PDF 转换器：Pillow 栅格 PDF + warning（`pdf.vector=false`），同时保留可编辑 SVG。
- 无 CJK 字体：设 `SCI_FIG_CJK_FONT`；否则记录 glyph 风险（SVG 仍正确）。
- 内容校验失败：先修 `canonical.json`，不要绕过校验直接手改输出；`finalize` 失败就是失败。
