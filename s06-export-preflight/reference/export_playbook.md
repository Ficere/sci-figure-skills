# 导出细节、失败修复与降级矩阵

## 1. 导出流程（`export_artwork.py` 内部顺序）

1. 读并归一化要求 JSON；`file_name` 定名，`format` 定容器；读 `/input/case.json` 的契约。
2. `matplotlib.use("Agg")`；按 `font` 设置 `font.family`（+ 可用 CJK 回退链）；
   `pdf.fonttype=42`、`ps.fonttype=42`（嵌入 TrueType 子集）。
3. `importlib` 加载作图脚本（**不**执行 `if __name__ == "__main__"` 块）；调用
   `make_figure()`；找不到时扫描模块内 `Figure`，再退到 `runpy(__main__)` 抓 pyplot 图。
4. 含 CJK 且含 `$...$` 的标签把简单 LaTeX（`^{-1}`/`_{2}`/`\mu`/`\times` 等）转 Unicode
   上/下标（mathtext 没有 CJK 回退）；记录到 `environment.text_rewrites`。
5. `fig.set_size_inches(width_in, height_in)`；按 `line_width_pt` / `min_line_width_pt` /
   `min_font_size_pt` 调整 artists。
6. 在目标 dpi 下 `fig.canvas.draw()`，测裁切/缺字/字体/线宽；若文字越界：
   `fig.tight_layout(pad=0.25)`（仅当没有真实布局引擎）→ 再对越界文字逐次缩小 15%（最多 3 轮）。
7. 导出：
   - **TIFF**：`savefig(tmp.png, dpi=dpi)` → Pillow 打开 → 目标颜色模式 → 写入 TIFF
     （`compression` 映射：none→raw、lzw→tiff_lzw、deflate→tiff_adobe_deflate、packbits、
     jpeg；`dpi=(dpi,dpi)`）。无 Pillow 时走 `tiff_io.write_tiff`。
   - **PDF**：`savefig(format='pdf', dpi=dpi, transparent=..., facecolor=...)`；字体 Type 42
     子集嵌入；`transparent=true` 写透明组；`color_mode=CMYK/L` 且存在 `gs` 时用
     ghostscript 转色，否则保留 RGB 并记录。
   - **EPS**：`savefig(format='eps', dpi=dpi, ...)`；`ps.fonttype=42` 嵌入字体（`/FontType 42`）；
     `color_mode=CMYK/L` 时把 `setrgbcolor`/`setgray` 颜色算子算术换算为
     `setcmykcolor`/`setgray`（保持矢量，不栅格化）。
8. 重新打开导出文件做 `preflight.measure_file`，与要求逐项比较写 `preflight.json`；
   写 `result.json`；尝试生成 `preview.png`（TIFF 缩略图 / pdftoppm / gs / 同 Figure 低清重渲染，
   并在 `preview_method` 注明是哪一种；`preview` **不是**导出文件的替代品）。

## 2. 格式要点

### TIFF
- 物理尺寸 = 像素数 / dpi；例如 85 mm @ 300 dpi → 1004 px。脚本设 `figsize` 后由
  matplotlib 取整得到 1003 px，实测 84.92 mm，在 ±0.2 mm 容差内。
- 压缩只有 Pillow 支持 LZW/PackBits/JPEG；无 Pillow 的 stdlib 通道写 none/deflate。
- `transparent=true` 需要 alpha：`color_mode=RGB` 时输出 RGBA、灰度时输出 LA（并在
  preflight 中让 `color_mode` 如实反映）。不带透明度的 RGB 不写 alpha。
- dpi 标签是真正的 Resolution 标签（ResolutionUnit=inch），不是只改文件头字符串。

### PDF
- 页面尺寸由 `figsize` 精确决定：宽 mm / 25.4 × 72 = MediaBox 宽（pt）。
- `pdf.fonttype=42` 写出 `/FontFile2` 子集；preflight 扫描 `/FontFile*`/Type3 判定嵌入。
- `transparent=true` 产出 PDF 透明组/ExtGState；preflight 扫描 `/ca`/`/CA`/`/SMask`/
  `/Group /Transparency` 判定。
- 矢量保留：`keep_vector` 检查输出内 `/Subtype /Image` 数量 ≤ 作图脚本原本的位图数。
- 不要把 PDF 栅格化成图片再塞回 PDF——那会破坏字体/矢量属性，preflight 会记录 raster 数。

### EPS
- `%%HiResBoundingBox` 给出精确页面尺寸（pt）。
- `ps.fonttype=42` 嵌入字体（文件内 `/FontType 42` 与 `%%BeginFont`）；preflight 以
  这些标记判断 `font_embedded`。
- matplotlib 3.11 不再支持 `cmyk=True`；本 Skill 自己把颜色算子转成 CMYK/灰度，仍是矢量。
- EPS 无 alpha；`transparent` 只表示"不画整页不透明底"，preflight 的 measured 会注明。

## 3. 失败项 → 修复动作

| 失败检查 | 常见原因 | 修复动作（改完重跑） |
|---|---|---|
| `format` | `file_name` 扩展名与 `format` 冲突 | 以 `format` 为准；必要时在规范 JSON 里改 `file_name` 扩展名 |
| `width_mm`/`height_mm` | 只识别到一边；单位没识别 | 按 `requirements_schema.md` 写规范键；确认 `unit` 字段 |
| `dpi` | TIFF 标签与要求差 >1 | 确认 `dpi` 是数字（不是字符串 `"300 dpi"` 也能解析）；重跑 |
| `color_mode` | `transparent=true` 把 RGB 变成 RGBA；或 CMYK 缺 gs | 规格自相矛盾时按 task.md 优先级设 `transparent:false`；PDF CMYK 需安装 gs |
| `compression` | Pillow 无 LZW/PackBits；或写成 deflate | 安装 Pillow 或换 `deflate/none`（若规格允许）；否则如实保留 fail |
| `font_family` | 目标字体不存在（被别名替代） | 安装字体；或在规范 JSON 写实际可用字体（若规格允许）并在报告说明 |
| `font_embedded` | PDF/EPS 后端未嵌入（Type 3 或 findfont 失败） | 确认 `pdf.fonttype=42`/`ps.fonttype=42`；检查 PDF `/FontFile*`；EPS `/FontType 42` |
| `transparent` | TIFF 缺 alpha；PDF 未写透明组 | TIFF 用 RGBA/LA；PDF 保持 `transparent=true`；EPS 看是否有整页填充 |
| `line_width_pt` / `min_line_width_pt` | 某些 artist 未被覆盖（如 colorbar outline） | 扩展 `_apply_layout_and_style` 覆盖对象类型，或在作图脚本里统一线宽 |
| `min_font_size_pt` | 刻度/图例字号低于下限 | 调 RC 参数或作图脚本；脚本已先抬高所有 Text |
| `file_size_bytes` | 尺寸 × DPI × 未压缩超出上限 | 用有损/压缩格式（LZW/deflate/jpeg），或按要求降 dpi（不能低于规格） |
| `text_clipped` | 缩小画布后标题/轴标签越界 | 脚本已 `tight_layout`+缩字；仍失败就得改作图脚本的 `figsize`/字体/标题换行（记录改动） |
| `missing_glyphs` | 目标字体无中文/希腊字母/特殊符号 | 用带 CJK 的字体（Arial Unicode MS/Noto/Songti 等）；混排公式的简单 LaTeX 会被转 Unicode；复杂 LaTeX 需改作图脚本或换字体 |
| `readable` | 文件损坏 / 外部渲染失败 | 用 `pdftoppm`/`gs` 复测；确认没有手工截断文件；HTTP 传输后校验字节数 |

## 4. 降级矩阵

| 缺失组件 | 影响 | 降级行为 |
|---|---|---|
| matplotlib | 无法执行作图脚本 | 写失败 `result.json`（error 说明）；若已有同名的外部文件则仍预检 |
| numpy/scipy/pandas（作图脚本依赖） | 脚本导入失败 | 写失败 `result.json`；不伪造图 |
| Pillow | TIFF 只能 stdlib 写出（none/deflate）；不能缩略图 | `tiff_io` 写 TIFF；preflight 用 stdlib 头解析；LZW 要求会 fail |
| ghostscript | PDF 无法转 CMYK/灰度；EPS/PDF 无渲染预览 | 保留 RGB；preflight 中 `color_mode` 如实 fail；`readable` 用结构校验 |
| pdftoppm | PDF 无真实回读预览 | `preview.png` 用同 Figure 低清重渲染，并注明不是导出文件回读 |
| 目标字体 | 字体检查 fail / 缺字 | 尝试别名；用 CJK 回退链；在 `missing_fonts`/`missing_glyphs` 记录 |

## 5. 幂等与复跑

同一输入再次执行会得到相同的 `preflight.json` 判定（时间戳除外）。若首次因规格字段
未识别而失败，改规范 JSON 后重跑即可；不需要清理输出目录（同名文件会被覆盖）。
