# preflight.json 与 result.json 结构

## preflight.json

`./scripts/preflight.py` 生成；**每个 measured 都来自对导出文件的实际读取或对真实
Figure 的渲染器测量**。结构：

```json
{
  "file": "figure_s6.tiff",
  "format": "tiff",
  "checks": {
    "format":            {"required": "tiff", "measured": "tiff", "pass": true, "method": "magic bytes + container parse"},
    "readable":          {"required": true, "measured": true, "pass": true, "method": "file re-open/render (...)"},
    "width_mm":          {"required": 85.0, "measured": 84.921, "pass": true, "method": "px/dpi or page box", "note": "tolerance ±0.2 mm; diff=0.079"},
    "height_mm":         {"required": 60.0, "measured": 59.944, "pass": true, "method": "..."},
    "physical_size":     {"required": {"width_mm": 85.0, "height_mm": 60.0}, "measured": {"width_mm": 84.921, "height_mm": 59.944}, "pass": true, "method": "same measurement as width/height"},
    "dpi":               {"required": 300.0, "measured": {"x": 300.0, "y": 300.0}, "pass": true, "method": "TIFF Resolution tags read back"},
    "color_mode":        {"required": "RGB", "measured": "RGB", "pass": true, "method": "decoded image mode"},
    "compression":       {"required": "lzw", "measured": "lzw", "pass": true, "method": "TIFF Compression tag read back"},
    "font_family":       {"required": ["DejaVu Sans"], "measured": ["DejaVu Sans"], "pass": true, "method": "matplotlib Text artists' resolved font family"},
    "font_embedded":     {"required": true, "measured": true, "pass": true, "method": "scan font programs in exported vector file"},
    "transparent":       {"required": false, "measured": false, "pass": true, "method": "alpha channel extrema read from decoded pixels"},
    "min_line_width_pt": {"required": 0.5, "measured": 0.5, "pass": true, "method": "min linewidth across all Line2D/Patch artists (pt)"},
    "file_size_bytes":   {"required": 4194304, "measured": 123430, "pass": true, "method": "os.stat of exported file"},
    "text_clipped":      {"required": 0, "measured": 0, "pass": true, "method": "Text.get_window_extent vs canvas bbox at export dpi"},
    "missing_glyphs":    {"required": 0, "measured": 0, "pass": true, "method": "matplotlib font warnings captured during draw/save"}
  },
  "items": [{"name": "format", "required": "tiff", "measured": "tiff", "pass": true, "method": "..."}],
  "all_pass": true,
  "failed": [],
  "unmapped_requirements": [],
  "measured": { "format": "tiff", "width_px": 1003, "height_px": 708, "dpi_x": 300.0, "dpi_y": 300.0, "mode": "RGB", "compression": "lzw", "physical_width_mm": 84.921, "physical_height_mm": 59.944, "file_size_bytes": 123430, "reader": "Pillow", "...": "..." },
  "figure_metrics": { "font_families": ["DejaVu Sans"], "font_sizes_pt": [9,10,...], "min_line_width_pt": 0.5, "line_widths_pt": [0.5,0.8,...], "clipped_texts": [], "missing_glyphs": [], "layout_repairs": ["..."], "size_inches": [3.346,2.362], "dpi": 300.0, "...": "..." },
  "generated_at": "2026-12-19T03:00:00Z"
}
```

- `checks` 是 dict（方便 `checks.dpi.pass`），`items` 是同一批检查的数组（方便顺序遍历）。
- 每个检查含 `required` / `measured` / `pass` / `method`；必要时有 `note`。
- `all_pass` = 所有检查 `pass is True`；`failed` 列出未通过项。
- 只有规格里出现的指标才生成对应检查；`readable` / `text_clipped` / `missing_glyphs`
  始终检查（图稿必须可读、图文完整）。
- `required` 来自归一化后的规范键；若看到 `unmapped_requirements`，说明原 JSON 有未被
  采用的键，请按 `requirements_schema.md` 建立规范映射后重跑。

### 各 measured 的来源（诚实性）

| 指标 | 来源 | 备注 |
|---|---|---|
| format | 文件头魔数 + 容器解析 | 不只看扩展名 |
| width/height_mm | TIFF: `width_px / dpi_x * 25.4`；PDF: MediaBox（pt/72*25.4）；EPS: HiResBoundingBox/BoundingBox | 容差默认 ±0.2 mm |
| dpi (TIFF) | 回读 Resolution 标签 | PDF/EPS 为矢量，只验证无内嵌栅格 |
| color_mode (TIFF) | Pillow 解码后的实际 mode | PDF：`/DeviceRGB` 等；EPS：`setcmykcolor`/`setrgbcolor` |
| compression (TIFF) | Compression 标签 | PDF/EPS 为流级设置，不臆测算法 |
| font_family | 真实 Text 对象经 `font_manager.findfont` 解析到的字体名 | 不是抄配置；缺失字体会显示为回退字体 |
| font_embedded | PDF: `/FontFile*` 或 Type3；EPS: `/FontType 42` / `%%BeginFont` / `/FontFile` | 仅矢量格式检查 |
| transparent | TIFF: alpha 极值 <255；PDF: alpha 状态/透明组/SMask；EPS: 无 alpha，核对无整页填充 | EPS 的 measured 是说明对象 |
| line_width | Figure 中所有可见 Line2D/Patch/Collection 的 `get_linewidth()` | 导出前来自实际 artists |
| text_clipped | 导出 dpi 下每个可见 Text 的 window extent 是否超出画布（排除视图外 tick） | 自动修复记录在 `figure_metrics.layout_repairs` |
| missing_glyphs | 渲染时 `matplotlib.mathtext` 日志 + Python warnings 中的缺字消息 | 中英混排/特殊符号被如实捕获 |
| readable | TIFF: Pillow load 或 stdlib 头解析；PDF/EPS: 外部渲染器若有则实际渲染，否则头+尾+页面盒+页数 | method 字段写明用的哪条路线 |

## result.json

```json
{
  "case_id": "SYN-S06-TIFF",
  "status": "completed",
  "file": "figure_s6.tiff",
  "exported_file": "figure_s6.tiff",
  "figure": "figure_s6.tiff",
  "output": "figure_s6.tiff",
  "format": "tiff",
  "preflight": "preflight.json",
  "all_pass": true,
  "failed_checks": [],
  "preflight_summary": {"format": true, "dpi": true, "...": true},
  "outputs": ["figure_s6.tiff", "preflight.json", "result.json", "preview.png"],
  "absolute_paths": {"figure_s6.tiff": "/app/output/figure_s6.tiff", "preflight.json": "/app/output/preflight.json", "result.json": "/app/output/result.json"},
  "preview": "preview.png",
  "preview_method": "Pillow thumbnail of exported TIFF",
  "requirements": { "...归一化后的规范要求..." },
  "environment": { "python": "...", "matplotlib": "...", "pillow": "...", "requested_fonts": [...], "resolved_fonts": [...], "missing_fonts": [...], "cjk_fallbacks": [...], "size_in_inches": [...], "dpi": 300.0, "layout_repairs": [...], "text_rewrites": [...] },
  "limitations": [],
  "output_contract": { "...来自 /input/case.json..." },
  "contract_field_map": {"artwork_file": "figure_s6.tiff", "preflight": "preflight.json"},
  "started_at": "...", "finished_at": "..."
}
```

- 若 `/input/case.json`（或要求 JSON 同目录/上级的 `case.json`）存在 `output_contract`，
  每个字段都会写进 `result.json`（顶层键），值优先用契约里的 `value/path`，否则按字段名
  （`file/artwork/figure/output` → 导出文件名；`preflight` → `preflight.json`；`result` →
  `result.json`）映射。
- 失败时仍有 `case_id`、`status:"failed"`、`error`（及 `traceback` 尾部）、`requirements_source`。
- 附加键（`preview`、`environment` 等）只是元数据，不替代契约字段。

## 如何复算预检

```bash
python3 scripts/preflight.py --file /app/output/<file_name> \
  --requirements /app/work/requirements.normalized.json \
  --figure-metrics /app/work/figure_metrics.json --out /app/work/preflight.recheck.json
```

导出脚本不会单独写 normalized/metrics 文件；需要复算时，可用 Step 2 的
`resolve_requirements` 结果与 `result.json` 中的摘要，或直接重新运行
`export_artwork.py`（幂等）。
