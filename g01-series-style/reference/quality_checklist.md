# 质量自检清单（对照 G01 评分维度）

> 题面评分维度：① 指定对象和素材是否用对；② 系列图的画法、配色和字体是否统一；
> ③ 需要保留的内容是否完整准确；④ 图稿和配置是否符合交付要求。另 GitHub 公开链接 5 分。
> 带 ★ 的项由 `finalize.py` 强制。

## ① 对象与素材用对

- [ ] ★ `assets_map` 的每个对象/素材在（目标）图出现，数量 ≥ `count`（`E_ASSET_NOT_USED`）
- [ ] ★ 素材文件确实来自输入（`W_ASSET_MISSING_FILE` 时如实说明，不伪造）
- [ ] 素材按对象语义放到对应占位（`<g data-object>`/`id`/文字标签）；`asset_mapping.json` 有
      `instances_by_figure` 与 `action`（替换/插入图标/追加）
- [ ] 素材自身颜色/字体/线宽也归一（`normalize_asset_subtree`）
- [ ] 不把 A 对象的素材用到 B 对象上；`target_figure` 限制被遵守

## ② 画法、配色、字体统一

- [ ] ★ 输出颜色 ∈ palette ∪ 保留中性色（`E_PALETTE_VIOLATION`）
- [ ] ★ 输出字体 = 规范字体（`E_FONT_MISMATCH`）
- [ ] ★ 字号在规范刻度（style 给了 sizes 时，`E_SIZE_MISMATCH`）
- [ ] ★ 线宽在规范刻度（`E_STROKE_MISMATCH`）
- [ ] 背景统一（`background`）；CSS 类颜色也被重写（`<style>` 规则）
- [ ] `style_config.json` 可独立复用（palette role/hex、fonts、sizes、stroke、raw_style、reuse）

## ③ 内容完整准确

- [ ] ★ 原有文字标签全部保留（terms 规范替换的等价形式算保留，`E_LABEL_LOST`）
- [ ] ★ 术语变体不残留（`E_TERM_VARIANT_LEFT`）
- [ ] ★ 画布方向不变（`E_ORIENTATION_CHANGED`）；画布尺寸变化仅素材条扩展并告警
- [ ] 元素数量/位置/transform/路径不变（`figure_manifest` 的 primitives before/after 可核对）
- [ ] 不新增科学标签/数字；素材自带标签与图标条标签仅作说明性文字（`W_LABEL_ADDED` 需说明）
- [ ] 术语表模式正确：映射型（variant/canonical）才替换，glossary 型不替换

## ④ 交付要求

- [ ] ★ 每图都有可编辑 SVG + PNG 预览（预览非空白，`E_PREVIEW_FAILED/E_PREVIEW_BLANK`）
- [ ] `style_config.json`、`asset_mapping.json`、`terminology.json`、`figure_manifest.json`、
      `change_log.json`、`audit_report.md`、`validation.json`、`result.json` 齐全非空
- [ ] `result.json` 含 `case_id` 与 `output_contract` 每个字段；`figures` 列出全部图稿文件
- [ ] 新增/替换图稿：`upsert_figure.py` 产出的新图通过同样检查，`upsert_log.json` 记录
- [ ] `change_log.json` 的修改动作、unresolved、notes 与实际一致（不虚报）
- [ ] 提交包只含文本文件（.md/.txt/.json/.csv/.svg/.py…）；不含 png/pdf/docx；无凭证

## 交付前 30 秒

- [ ] `python3 scripts/finalize.py --work /app/work --output /app/output` → `FINALIZE PASS`
- [ ] 打开 `series_a.png`/`series_b.png` 看：文字完整、素材在位、配色统一、无空白/重叠新问题
- [ ] `result.json`：`case_id`、合同字段、`figures` 列表、`summary.validation == "PASS"`
- [ ] `upsert_figure.py --figure NEW.svg` 通过（若案例有新增图）
