# SUBMISSION — series-figure-style-unifier（科研绘图 G01：系列图的素材与风格统一）

作品：**series-figure-style-unifier**（`SKILL.md` + `scripts/` + `reference/` + `templates/` + `examples/`）
公开链接：https://github.com/Ficere/sci-figure-skills/tree/main/g01-series-style

## 好任务

**面向什么任务**：把一套系列科研图（本 family 的公开清单：`inputs/series/series_a.svg`、`series_b.svg`…，
`style.json`；有素材的案例另有 `assets_map.json` 与 `sample_tube.svg`/`incubator.svg`/`plate_reader.svg`；
有术语的案例另有 `terms.csv`）统一到同一套视觉规则：配色、字体、字号、线宽、对象素材图标。
同时要求：**原有科学内容、文字标签、版面方向与节点结构不丢**；新增/替换一张图时继续沿用已确认的
素材与样式规则；交付真实图稿（可编辑 SVG + PNG 预览）、可复用样式配置、素材对应关系与 `result.json`。

**明确不处理**：不重新设计科学内容、不增删节点/关系、不重排布局；不做栅格/照片的风格迁移；
不从零生成新图；不臆造缺失素材。

**为什么值得做**：系列图不一致是投稿与评审的常见扣分点（同类对象画法不同、配色/字体/字重不统一、
新增图重调细节）。现有 Agent 要么"重新画一张"（丢原有内容/标签），要么只给配色建议（不落地）。
本作品把"统一"做成**可复现的确定性归一**：一份 `style_config.json` 当唯一事实源，逐图只改表现属性、
按映射就地替换素材、逐项校验标签与方向保留，并能用同一配置把新图接进来（`upsert_figure.py`）——
是可直接交稿的图稿 + 可继续复用的规则，不是建议。

## 好作品

**分工**：
- `SKILL.md`：触发条件、5 条不变量、运行契约、Step 0–7 可复制命令、错误码修法表、异常处理表。
- `scripts/`（全部 Python 标准库；PNG 预览按级联用 cairosvg/rsvg-convert/inkscape/resvg/ImageMagick
  → 内置 Pillow 光栅器）：
  - `read_case.py` 发现 figures/assets/style/assets_map/terms（`case_overrides.json` 可改）；
  - `svg_model.py` SVG 解析/写回/样式/CSS/变换/路径展平/bbox；`svg_inventory.py` 清点每图颜色、
    字体、字号、线宽、标签、id/data-*、特性；
  - `style_profile.py` 从 `style.json` + 全系列观察生成 `style_config.json`（palette roles/hex、
    字体族、字号刻度、线宽、background、显式 color map、raw_style、unresolved）；
  - `assets.py` 容错解析 `assets_map.json` 与占位匹配；`apply_style.py` 逐图归一颜色/字体/
    字号/线宽/背景、`terms.csv` 规范替换、占位→素材替换（`<g>` 保留 text、rect/use/shape、
    标签上方插图标、数量复制、无占位时图标条），素材自身也归一；
  - `svg_raster.py` SVG→PNG（多后端 + 内置 Pillow：rect/circle/ellipse/line/polyline/polygon/
    path/text/use、组继承、transform、CSS 类、渐变首色、opacity、CJK 字体）；
  - `finalize.py` 硬门禁（调色板/字体/字号/线宽/标签保留/术语变体/方向/素材覆盖/预览非空白）
    + 组装 `/app/output`（每图 svg+png、`style_config.json`、`asset_mapping.json`、
    `terminology.json`、`figure_manifest.json`、`change_log.json`、`audit_report.md`、
    `validation.json`、`result.json`）；
  - `upsert_figure.py` 复用已确认规则处理新增/替换图稿并做同样式检查；
  - `selfcheck.py` 合成案例全流程 + 复用 + 负例。
- `reference/`：风格规则（改哪些/不改哪些、颜色映射细节）、素材映射与占位约定、输入输出契约、
  质量清单。`templates/`：style_config / result 骨架。`examples/synthetic_case/`：自造两张系列图 +
  样式 + 3 个素材 + 术语 + 新增图；`examples/example_output/`：自检产物（标明示例）。

**主要判断规则**：颜色 → 显式 map → 调色板精确 → 加权 RGB 最近色；中性灰/黑/白距调色板 >90 保留
（可读性）。`style.json` 给了字号刻度才 snap；线宽同理由 style 或全系列众数。标签/位置/方向/
路径永不变（除 terms 规范替换）；素材必须按对象/目标图/数量出现（`E_ASSET_NOT_USED`）。
校验不过不组装（`finalize` 退出码 1）。

**调用与复用**：`probe_env → read_case → svg_inventory → style_profile → apply_style → finalize`；
新图 `upsert_figure.py --work /app/work --figure NEW.svg --out /app/output`。换案例只换 `/input`；
脚本无案例硬编码、无预置答案。

## 好效果

**实际做过的验证（可复跑）**：`selfcheck.py` → `RESULT: PASS (44/44 checks)`（合成案例，非隐藏案例；
以带 Pillow 的 Python 运行）。真实跑了完整流程：

- `style.json` 解析出 palette 7 色（含 role）、字体 `DejaVu Sans`、字号刻度 `[11,14,20]`（snap）、
  线宽 `[1.6]`、背景 `#ffffff`；
- series_a 的 8 种杂色（#4472C4/#ED7D31/#70AD47/#3B7DDD/…）全部映射到调色板（`#4472c4→#1f77b4`、
  `#ed7d31→#ff7f0e` 等），Times New Roman/Arial/Helvetica → DejaVu Sans，字号 22/15/12 → 20/14/11，
  线宽 2.2/1/1.5 → 1.6；`离心管→样本管`、`恒温箱→培养箱`、`酶标仪→读板机` 术语替换；
  sample_tube 占位替换后按 `count: 2` 并排复制 2 个，plate_reader 在组占位与文字标签两处各插 1 个，
  incubator 在 series_b 组占位替换；
- `finalize PASS`：12 个交付物非空；输出颜色 ⊆ 调色板 ∪ 保留中性色（`#a5a5a5` 保留）；
  字体全为 DejaVu Sans；字号 ⊆ {11,14,20}；线宽全 1.6；标签 A 5→5、B 4→4（术语替换后等价）；
  方向保持；PNG 1280×720 非空白；`result.json` 含 `case_id` 与其余 4 个合同字段（合同共 5 键），`figures` 为
  `["series_a.svg","series_a.png","series_b.svg","series_b.png"]`；
- **人工看图**：打开输出的 `series_a.png`、`series_b.png`，中文标题/标签、两个样本管图标、读板机与
  培养箱图标、配色与线宽正常，标签无丢失（内置 Pillow 光栅器渲染）；
- **复用测试**：`upsert_figure.py` 对新增 `series_c.svg`（Verdana/Calibri/#5B9BD5/#FFC000）输出
  PASS：字体/字号/线宽/颜色全部沿用既有配置，标签保留、plate_reader 素材占位替换，写入
  `upsert_log.json` 并追加 manifest；重复执行不加 `--replace` 会拒绝覆盖；
- **确定性**：重跑 `apply_style`+`finalize` 输出 SVG 字节一致；
- **7 个负例**逐个命中预期错误码：加调色板外颜色→`E_PALETTE_VIOLATION`、改字体→`E_FONT_MISMATCH`、
  删标签→`E_LABEL_LOST`、删 incubator 素材→`E_ASSET_NOT_USED`、把"样本管"改回"离心管"→
  `E_TERM_VARIANT_LEFT`、删归一化 svg→`E_OUTPUT_MISSING`、改画布方向→`E_ORIENTATION_CHANGED`。

**仍会失败/有限制**：隐藏 4 个案例（01-01…01-04：2/3 张系列图、assets_map+3 素材、terms.csv 等，
见公开 input_manifest）的具体文件结构/字段未见；`assets_map` 结构/占位命名若与假设不同，按
`asset_mapping.md` 与 `asset_mapping.json` 调整，无占位时素材走底部图标条并告警。内置 Pillow
预览是近似渲染（不支持 clipPath/滤镜/文字旋转）；调色板最近色映射可能合并语义相近的颜色，
可用 `color_direct_map` 纠正。**没有做过的验证**：未在平台隐藏案例上运行、未做基础 Agent 对照
打分（由平台在固定案例上产生）；本文件不含平台分数；`examples/example_output/` 是合成示例。
