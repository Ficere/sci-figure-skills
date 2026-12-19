---
name: scientific-artwork-export-preflight
description: 按技术要求 JSON 把 matplotlib 作图的科研图稿导出为 TIFF/PDF/EPS，并对真实生成文件做预检（格式、物理尺寸、DPI、颜色模式、压缩、字体嵌入、透明度、线宽、文件大小、可读性、文字裁切与缺字），产出被测文件 + preflight.json（required/measured/pass + all_pass）+ result.json。适用于“规范导出与文件检查”类任务：给定要求配置与含 make_figure() 的作图脚本，导出指定文件并如实报告实测结果。
---

# 科研图稿：规范导出与文件检查

把「技术要求 JSON + 提供 `make_figure()` 的 matplotlib 作图脚本」变成
**符合规格的真实图文件 + 逐项实测的 `preflight.json` + 统一约定的 `result.json`**。
核心原则：**导出是确定的；预检只写从磁盘文件回读/真实渲染测到的值**，不把
"文件头改了 dpi" 或 "插值放大" 说成恢复高分辨率，也不声称在任何未运行过的外部软件里验证过兼容性。

## 何时使用

触发示例：「按 requirements.json 把这张 matplotlib 图导出成 600 dpi LZW TIFF」
「图稿导出后边缘文字被裁、特殊符号缺失，帮我按规范导出并检查」
「把这幅图导出为 PDF/EPS 并检查字体嵌入、透明度、线宽和文件大小」
「export figure with required physical size / DPI / colour mode / compression and preflight it」。

不适用（不要用本 Skill）：从零做科学数据分析或重新设计研究内容；无 `make_figure()`
的纯图像后处理；把位图"放大"冒充原生高分辨率；对未安装的软件声称已实测兼容。

## 不变量（不能破）

1. **不改科学内容**：作图脚本的曲线、数据、坐标、标签由脚本决定。默认只做导出所必需
   的版面/字号/线宽适配（`tight_layout`、缩小越界文字、把要求的线宽/字号设到下限以上）。
   若你改了图的任何可见内容，必须在 `result.json.environment.text_rewrites` /
   `notes` 里写明。
2. **物理尺寸优先**：目标 `width_mm × height_mm` 由 `fig.set_size_inches()` 落地，
   绝不靠 `bbox_inches='tight'` 事后裁切来"凑"尺寸。
3. **预检必须实测**：`preflight.json` 的 `measured` 来自重新打开导出文件（Pillow /
   容器解析 / 外部渲染器）以及对实际 Figure 的渲染器测量（字体、线宽、裁切、缺字）。
4. **如实降级**：缺 Pillow 时 TIFF 走纯标准库写出（仅 none/deflate）；缺 ghostscript
   时 PDF 不能转 CMYK —— 导出可导出部分并让 `preflight` 对应项 `pass:false` 或明确记录；
   任何情况下都要写出 `result.json`（失败时 `status:"failed"` + `error`）。
5. **不编造**：所有 required/measured 值、工具名、验证过的内容都必须能复现。

## 运行时契约

- 输入（隐藏案例由平台提供，位置以 `/input` 为准）：技术要求 JSON（字段名可能变体）+
  作图脚本（`make_figure()` 返回 `matplotlib.figure.Figure`）。可能还有 `/input/task.md`、
  `/input/case.json`（含 `case_id` / `output_contract`）。
- 输出目录（第三个参数，通常是 `/app/output`）：
  - `<file_name>`：按配置导出的 TIFF / PDF / EPS（名称与格式来自配置的 `file_name` 字段）
  - `preflight.json`：每项 `required` / `measured` / `pass` + `all_pass`
  - `result.json`：含 `case_id`、`output_contract` 每个字段（若有契约）、导出文件与检查摘要
  - 可选 `preview.png`：便于人工/多模态自检（**不是**导出文件的替代品）
- 脚本调用方式（题目约定，可原样执行）：

```bash
python3 /skills/weekly-skill/scripts/export_artwork.py <要求.json> <作图脚本.py> <输出目录>
```

- Skill 目录：`/skills/weekly-skill`；工作目录 `/app/work`（中间文件放这里）。
- 运行预算：64 次模型请求 / 900 s；本 Skill 全程确定性、单进程、无网络。

## 工作流（按顺序，别跳步）

### Step 0 — 侦察环境（约 5 秒）

```bash
SKILL=/skills/weekly-skill; W=/app/work; O=/app/output
mkdir -p "$W" "$O"
python3 "$SKILL/scripts/probe_env.py" --work "$W" --out "$W/env.json"
```

看 `matplotlib`、`PIL`、`gs`、`pdftoppm`、`fonts_found`（尤其目标字体是否存在、有无 CJK 字体）。
缺 matplotlib → 无法运行作图脚本；仍可写失败 `result.json`（见"异常与降级"）。

### Step 1 — 读题、定位输入

```bash
python3 "$SKILL/scripts/inspect_inputs.py" --input /input --out "$W/inputs.json"
ls -la /input
```

- **完整读 `/input/task.md`**（若有）与技术要求 JSON 原文；确认 `file_name` 名称/扩展名、
  目标格式、尺寸、DPI、颜色模式、压缩、字体（是否要求嵌入）、透明度、线宽、文件大小上限。
- `inspect_inputs.py` 只是猜测：它会按关键词给 JSON/脚本打分。**自己核对**哪个 JSON 是
  技术要求、哪个 `.py` 提供 `make_figure()`。
- 若存在 `/input/case.json`，读它的 `case_id` 与 `output_contract`（本脚本会自动读取并
  把契约字段写进 `result.json`）。

### Step 2 — 归一化核对（关键）

本 Skill 的要求解析器容错读取常见字段名（详见 `reference/requirements_schema.md`），
但隐藏案例可能用没见过的键。先导出归一化结果核对：

```bash
python3 - <<'PY'
import sys, json
sys.path.insert(0, "/skills/weekly-skill/scripts")
from spec_utils import load_json
from export_artwork import resolve_requirements
data = load_json("/input/<要求>.json")   # 换成实际文件名
req = resolve_requirements(data, "/input/<要求>.json")
print(json.dumps({k: req.get(k) for k in (
    "file_name","format","width_mm","height_mm","dpi","color_mode","compression",
    "font","font_embed","transparent","background","line_width_pt","min_line_width_pt",
    "min_font_size_pt","max_file_size_bytes","keep_vector","unmapped_keys")}, ensure_ascii=False, indent=2))
PY
```

- `height_mm/width_mm` 为 `null` 但 JSON 里明显有尺寸 → 字段名没被识别，见 `unmapped_keys`。
  把未识别字段**映射成规范键**写一份 `/app/work/requirements.resolved.json` 再运行脚本
  （规范键名见 `reference/requirements_schema.md`；原文件不要改坏）。
- 字体存在性：`probe_env.py` 的 `fonts_found` 显示 `false` 时，脚本会尝试常见别名
  （Arial→Liberation Sans/DejaVu Sans、宋体→Songti SC/STSong、黑体→Heiti SC 等）并在
  `result.json.environment.missing_fonts` 如实记录。若要求字体确实不可得，preflight 会
  `font_family: pass:false` —— 不要伪造成通过；可以按 `reference/export_playbook.md`
  的替代方案处理后重跑，并在报告中写明。
- 含中文且含 `$...$` 的标签：matplotlib 的 mathtext 不支持 CJK 回退，脚本会把
  `$^{-1}$`、`$_{2}$` 这类简单 LaTeX 转成 Unicode 上/下标（如 `g⁻¹`），并记录在
  `environment.text_rewrites`。复杂 LaTeX（`\frac` 等）不会被改写，缺字会在 `preflight`
  的 `missing_glyphs` 如实暴露。

### Step 3 — 执行导出 + 预检

```bash
python3 "$SKILL/scripts/export_artwork.py" \
  /input/<要求>.json /input/<作图脚本>.py "$O"
```

会依次：读要求 → 设置尺寸/字体/线宽/字号 → 加载脚本调用 `make_figure()` → 真实渲染测量
（裁切、缺字、字体、线宽）→ 必要时修复（`tight_layout` / 缩小越界文字）→ 导出文件
→ 重新打开导出文件实测 → 写 `preflight.json` 与 `result.json`。

脚本打印一行 JSON 摘要：`status`、`all_pass`、`failed_checks`。`rc` 恒为 0（失败也写
`result.json`），**判断成败看 `result.json.status` 与 `all_pass`**。

### Step 4 — 自检（必须）

1. 读 `$O/preflight.json`：逐项看 `checks.*.pass`；重点：
   - `format`、`width_mm`/`height_mm`、`dpi`、`color_mode`、`compression`
   - `font_family`、`font_embedded`、`transparent`、`line_width_pt`/`min_line_width_pt`
   - `file_size_bytes`、`readable`、`text_clipped`、`missing_glyphs`、`keep_vector`
2. **实际看图**：能多模态就看 `$O/preview.png`（或对 TIFF 用 Pillow 转 PNG）；检查
   标题/轴标签/图例/单位是否完整、边缘是否被裁、中文/希腊字母/上下标是否正常。
   若不能看图，用 `measure_figure` 的 `clipped_texts` / `missing_glyphs` 证据并在报告
   如实写"未人工目视"。
3. 失败项处理（见 `reference/export_playbook.md` 的"失败项 → 修复动作"表）：
   - `text_clipped`：脚本已自动 `tight_layout` + 缩小越界文字；仍失败可降低字号要求/
     在作图脚本里改 `figsize` 或标签内容（要记录改动）后重跑。
   - `missing_glyphs`：换可用字体/添加 CJK 回退（装字体不可行时在报告中如实写）；
   - `font_family`：目标字体不存在 → 确认是否允许替代；不要改 `preflight` 结果；
   - `color_mode`（TIFF）：检查是否因 `transparent=true` 导致 RGB→RGBA —— 规格自相矛盾时
     以 `color_mode` 为准并把 `transparent` 设为 false，或按 task.md 明确优先级；
   - `compression`：Pillow 缺 LZW/PackBits 支持时退回 deflate 并如实报 fail；
   - `readable`：用 `probe_env` 给的渲染器复测；缺渲染器时结构校验通过也会通过。
4. 重跑是幂等的：同一输入重复执行会得到一致的文件与检查结果。

### Step 5 — 交付

确认 `$O` 下存在：`<file_name>`、`preflight.json`、`result.json`（+ 可选 `preview.png`）。
`result.json` 必须包含 `case_id` 与（若 `/input/case.json` 有）`output_contract` 的每个字段。
需要给用户/评审看的摘要写到 `/app/work/export_report.md`（不要放进提交包）。

## 判断规则速查（详见 reference）

| 规格项 | 处理 | 测量来源 |
|---|---|---|
| 格式 TIFF/PDF/EPS | 目标文件名扩展名由 `file_name` 决定；格式取自 `format` 或扩展名 | 魔数 + 容器解析 |
| 物理尺寸 | `fig.set_size_inches(w_in, h_in)`；只给一边则等比 | TIFF: px/dpi；PDF: MediaBox；EPS: BoundingBox |
| 分辨率 dpi | `fig.savefig(dpi=...)`；TIFF 写 Resolution 标签 | TIFF 标签回读；PDF/EPS 仅验证矢量（无内嵌栅格） |
| 颜色模式 | TIFF: RGB/L/RGBA/LA/CMYK/1；PDF: RGB（L/CMYK 需 ghostscript）；EPS: RGB→颜色算子转 CMYK/灰度 | 解码 mode / 页面色彩算子 |
| 压缩 | TIFF: none/lzw/deflate/packbits/jpeg；PDF/EPS 的压缩为内部流，不臆测 | TIFF Compression 标签 |
| 字体 | `font.family` 设为要求字体；缺失尝试别名并记录 | Figure 各 Text 的实际解析字体 |
| 字体嵌入 | `pdf.fonttype=42`、`ps.fonttype=42`（Type 42 子集） | PDF `/FontFile*`/Type3；EPS `/FontType 42`/`%%BeginFont` |
| 透明度 | `transparent` → `savefig(transparent=True, facecolor='none')`；TIFF 用 alpha 通道 | TIFF alpha 极值；PDF 透明组/ExtGState/SMask；EPS 无 alpha，核对无整页填充 |
| 线宽 | 精确值设全部 Line2D/Patch/Collection；最小值则抬高低于下限的线 | Figure artists 的 `get_linewidth()` |
| 文件大小 | 压缩/DPI 控制；不通过则如实 fail | `os.stat` |
| 图文完整 | 渲染器测每个可见 Text 的 bbox、捕获缺字警告 | `Text.get_window_extent` + 字体/渲染日志 |

## 异常与降级（任何输入都要有 result.json）

- **matplotlib 缺失**：写出 `result.json`（`status:"failed"`、`error` 说明），若已有导出
  文件仍尝试预检；不伪造文件。
- **作图脚本异常 / 没有 `make_figure()`**：`status:"failed"`，`error` 保留原因；不生成
  假图；若脚本以 `__main__` 方式出图，脚本会兜底用 `runpy` 执行并抓取 Figure。
- **要求 JSON 不合法**：`status:"failed"`，`result.json` 仍有 `case_id`（退化为文件名）。
- **Pillow 缺失**：TIFF 走 `tiff_io.py` 纯标准库路径（PNG 解码 + TIFF 写出，支持
  none/deflate；LZW/PackBits 会退回 deflate 并在 preflight 如实 fail）。PDF/EPS 不依赖 Pillow。
- **ghostscript 缺失**：PDF 的 CMYK/灰度转换不可用 → 保持 RGB 并记录；preflight 的
  `color_mode` 如实给 fail（若规格要求 CMYK）。
- **外部渲染器缺失**：PDF/EPS 的 `readable` 退化为结构校验（头/尾/页面盒/页数），
  `preflight` 用 `method` 字段写明只做了结构校验，不声称做过像素级渲染。

## 质量清单（交付前逐条确认）

- [ ] `<file_name>` 真实存在、非空、格式魔数正确、可被重新打开
- [ ] 物理尺寸、DPI、颜色模式、压缩与要求一致（或在 `preflight` 中如实 fail）
- [ ] 字体是要求字体（或已知别名），嵌入要求已满足
- [ ] 透明度处理正确；线宽/字号满足下限
- [ ] `preflight.json` 有 `checks`/`items`、每项 `required/measured/pass`、`all_pass`，
      且 `measured` 是实测而非抄配置
- [ ] `result.json` 有 `case_id` + `output_contract` 字段（若有），路径为相对文件名
- [ ] 实际看过图（或如实说明没看），没有边缘裁切/缺字/漏图例
- [ ] 未声称未做过的验证（如"已确认兼容 Adobe Illustrator"）

## 参考文件

- `reference/requirements_schema.md` — 规范字段、别名、单位与容错读法
- `reference/preflight_schema.md` — `preflight.json` / `result.json` 结构与每项测量方法
- `reference/export_playbook.md` — TIFF/PDF/EPS 导出细节、失败项修复表、降级矩阵
- `reference/quality_checklist.md` — 交付前逐项核对

## 限制

- 只处理本 Skill 支持的 TIFF/PDF/EPS（SVG/PNG 目标不在题目范围）。
- 不保证识别所有尚未见过的规格字段名：未识别的会进入 `unmapped_keys`，需按 Step 2 映射。
- EPS 无 alpha 通道；"透明"只体现为不画整页底色，`preflight` 会注明。
- 字体替代只到"可用字体的别名"为止；目标字体真不存在时不会伪造通过。
- 平台隐藏案例与 rubric 无法在本地复现；本 Skill 不含任何平台分数。
