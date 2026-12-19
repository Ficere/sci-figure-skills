# SUBMISSION — 科研绘图·规范导出与文件检查（S06）

## 好任务

**面向任务**：给定一份“技术要求 JSON”（目标文件名/格式、物理尺寸、DPI、颜色模式、压缩方式、
字体与字体嵌入、透明度、线宽/字号、文件大小上限等）和一个提供 `make_figure()` 的
matplotlib 作图脚本，按规格把图稿**真实导出**为 TIFF / PDF / EPS，并对磁盘上的导出文件
**逐项实测**，生成 `preflight.json`（required / measured / pass / all_pass）与统一约定的
`result.json`。

**典型输入**：`/input` 下的要求 JSON（字段名可能是 `width_mm`/`figure_size`+`unit`/
`resolution`/`color_space` 等各种变体）、作图脚本（`make_figure()` 返回 `Figure`）、
`task.md`，可能还有含 `output_contract` 的 `case.json`。  
**期望产出**：按 `file_name` 命名的 TIFF/PDF/EPS、`preflight.json`、`result.json`
（可选 `preview.png` 供看图自检）。

**明确不处理**：不重新做科学数据分析、不改实验曲线与科学结论；不把位图插值/改 DPI
标签说成“恢复原生高分辨率”；不对未安装/未运行的外部软件声称“已验证兼容”；
不处理 SVG/PNG 目标导出；不识别未知物相或生成新图稿。

**为什么值得做**：科研图“预览正常、导出后文字被裁/特殊符号缺失/文件打不开/尺寸与
分辨率不合规”是投稿与评审中的高频交付事故；把规格解析、格式导出和基于真实文件的
预检固化成可复用 Skill，可以让 AI 在任意新案例上按同一套可核对步骤交付，而不是靠
“看起来对”的截图或手改元数据。

## 好作品

**入口与分工**

| 文件 | 职责 |
|---|---|
| `SKILL.md` | 触发条件、不变量、运行时契约、5 步工作流、判断规则速查、异常降级、质量清单 |
| `scripts/export_artwork.py` | 主脚本：`export_artwork.py <要求.json> <作图脚本.py> <输出目录>`；归一化要求 → 加载作图脚本取得 Figure → 尺寸/字体/线宽/字号适配 → 渲染测量与版面修复 → 导出 TIFF/PDF/EPS → 真实文件预检 → 写 `preflight.json` + `result.json`（含契约字段） |
| `scripts/spec_utils.py` | 键归一化（含中文键）、嵌套/数组容器读取、单位换算、别名查找；未识别键不丢弃 |
| `scripts/preflight.py` | 对真实文件的测量（TIFF/PDF/EPS 魔数、尺寸、DPI、颜色、压缩、字体嵌入、透明度、可读性）与逐项 required/measured/pass 评估 |
| `scripts/tiff_io.py` | Pillow 不可用时的纯标准库 PNG 解码 + TIFF 写出/读取（none/deflate） |
| `scripts/probe_env.py` | 侦察 matplotlib/Pillow/gs/pdftoppm/字体/CJK 回退 |
| `scripts/inspect_inputs.py` | 只读扫描输入目录，给要求 JSON 与作图脚本打分并给建议命令 |
| `scripts/selfcheck.py` | 合成案例全链路自检（TIFF/PDF/EPS、嵌套规格、中文混排、负例、降级单元测试、异常路径） |
| `reference/*.md` | 要求字段与别名、preflight/result 结构、导出与失败修复手册、交付核对清单 |
| `examples/` | 合成示例脚本与三份示例要求（仅用于自检，非隐藏案例） |

**主要步骤与判断规则**

1. **容错解析要求**：键归一化 + 别名表 + 嵌套容器（`requirements`/`figure_size`/
   `resolution`/`unit` 等）；`_mm/_cm/_in/_px` 与字符串单位自动换算；识别不到的关键字段
   进入 `unmapped_keys`，由 AI 按 `reference/requirements_schema.md` 映射后重跑。
2. **取得 Figure**：`importlib` 加载但不执行 `__main__`；调用 `make_figure()`；
   找不到时扫描模块内 `Figure`，再退到 `runpy(__main__)`（屏蔽 `plt.show`）抓取。
3. **按规格落地**：`set_size_inches` 精确尺寸（绝不用 `bbox_inches='tight'` 凑尺寸）；
   设置要求字体（缺字体尝试别名并记录，附 CJK 回退链）；含中文又含 `$...$` 的标签把
   简单 LaTeX 转 Unicode 上/下标（mathtext 无 CJK 回退）；精确线宽/最小线宽/最小字号
   统一应用到实际 artists。
4. **渲染自检与修复**：目标 DPI 下真实绘制，测每个可见 Text（排除视图外 tick）的
   bbox 是否越界，捕获 `matplotlib.mathtext` 日志与 warnings 中的缺字；必要时
   `tight_layout` + 缩小越界文字（最多 3 轮），记录 `layout_repairs`。
5. **格式导出**：TIFF 用 Pillow 落色/压缩/dpi（无 Pillow 走 stdlib）；PDF 用 Type 42
   嵌入字体与透明组；EPS 用 Type 42 嵌入，CMYK/灰度通过改写颜色算子保持矢量。
6. **真实文件预检**：重新打开/解析导出文件 + 汇总真实 Figure 渲染测量，逐项写
   `required`/`measured`/`pass`/`method`；`all_pass` 汇总；任何失败项如实 fail。
7. **复用**：所有规则由要求 JSON 驱动，无案例硬编码；新格式/新规模只需重跑同一命令；
   `result.json` 自动读取 `/input/case.json` 的 `output_contract` 并填写每个字段。

**可靠性设计**：任何异常（坏 JSON、无 `make_figure`、作图脚本抛错、matplotlib 缺失）
都仍写出 `result.json`（`status:"failed"` + `error`）；缺 Pillow/ghostscript 有明确的
降级路径并在 `preflight` 中如实反映；`preflight.measured` 从不抄配置。

## 好效果

以下均为**实际运行**（本地 macOS + Python 3.14 + matplotlib 3.11.2 + Pillow 13.0.0；
合成案例，非隐藏/正式案例），命令：

```bash
MPLCONFIGDIR=work/.mplconfig python3 outputs/scripts/selfcheck.py --work work --out work/selfcheck_report.json
# → all_ok: true（5 个合成案例 + 1 组降级单元测试 + 3 条异常路径）
```

**合成案例结果**（每例真实写出文件并重新读取预检）：

| 案例 | 规格要点 | 实测结果 |
|---|---|---|
| `s6_tiff_rgb_lzw` | 85×60 mm，300 dpi，RGB，LZW，DejaVu Sans，不透明，最小线宽 0.5 pt，≤4 MB | 1003×708 px；84.921×59.944 mm；dpi 300/300；RGB；LZW；123,430 bytes；`all_pass:true` |
| `s6_pdf_transparent` | 120×80 mm，600 dpi，RGB，透明背景，字体嵌入，最小线宽 0.5 pt | MediaBox 340.157×226.772 pt → 120.000×80.000 mm；`/FontFile2`×2；透明组被识别；无内嵌栅格；`all_pass:true` |
| `s6_eps_cmyk` | 90×60 mm，600 dpi，CMYK，字体嵌入，不透明，最小线宽 0.5 pt | BoundingBox 255.118×170.078 pt → 90.000×60.000 mm；`/FontType 42`；`setcmykcolor` 44 处（矢量）；`all_pass:true` |
| `s6_tiff_gray_cn_nested` | 嵌套 `requirements`：`figure_size:[100,70]`+`unit:"mm"`、`resolution:[600,600]`、`color_space:"grayscale"`、`compression:"deflate"`、`line_width_pt:0.8`、`font:"Arial"`、`max_file_size:"2 MB"`；图含中文+`$^{-1}$` | 100×70 mm、600 dpi、mode L、deflate、2362×1653 px；CJK 回退链生效、`比容量 (mAh g$^{-1}$)` → `比容量 (mAh g⁻¹)` 并记入 `text_rewrites`；线宽全 0.8；`all_pass:true` |
| `s6_negative_size_limit`（负例） | 同上 TIFF 但 `max_file_size_bytes:1000` | `all_pass:false`，`failed_checks:["file_size_bytes"]`（123 KB > 1000 B，如实失败） |

**降级单元测试**：`tiff_io.decode_png` → `to_rgb8` → `write_tiff(deflate)` 写出 900×540
RGB TIFF（62,598 bytes），Pillow 交叉读取 `mode=RGB, compression=tiff_adobe_deflate,
dpi=(150,150)`；把 `PIL` 置空后 `preflight._measure_tiff` 仍通过 stdlib 头解析读到
`width=900, height=540, mode=RGB, compression=deflate, dpi=150, readable=true`。

**异常路径**（全部 `rc=0` 且写出 `result.json`）：坏 JSON → `status:"failed"` +
`cannot read requirements JSON`；无 `make_figure()` → `status:"failed"` +
`figure script did not yield a matplotlib Figure`；作图脚本抛错 → `status:"failed"` +
`RuntimeError: boom`。

**目视验证**：打开过 `s6_tiff_rgb_lzw` 与中文灰度案例的 `preview.png`：标题、中文轴标签、
图例、上标负一次方、刻度均完整，无越界/缺字；灰度案例颜色正确转为灰度。

**已知限制（如实）**：隐藏案例的规格字段名未见过时需按 `unmapped_keys` 映射一次；
目标字体在本机不存在时只能替代并如实报 `font_family:false`；matplotlib 3.11 的 EPS
不原生支持 CMYK，本 Skill 用颜色算子换算（已是矢量 CMYK，但不是由后端直接生成）；
EPS 无 alpha 通道；PDF CMYK/灰度需要 ghostscript；未在平台隐藏案例上运行，本提交
不含任何平台分数。
