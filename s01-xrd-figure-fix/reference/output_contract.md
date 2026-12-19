# 输出契约：figure.svg / figure.png / issues.json / result.json

## 1. 输出目录

| 文件 | 必需 | 说明 |
|---|---|---|
| `figure.svg` | 是 | 修复后的矢量图（只改错误文本/颜色；曲线 `d` 与坐标位置不变） |
| `figure.png` | 是 | 用包内 `tools/svg2png.py` 从修复后的 `figure.svg` 重新导出（不是旧 PNG 复制） |
| `issues.json` | 是 | 逐项问题/修复/未解决/核对记录 |
| `result.json` | 是 | 统一约定（`case_id`、`output_contract` 字段、摘要、输出清单） |

## 2. issues.json

```json
{
  "case_id": "SYN-S01-XRD",
  "summary": {
    "total": 11, "fixed": 11, "unresolved": 0,
    "by_type": {"peak_label": 2, "hkl_label": 2, "card_number": 3,
                 "sample_name": 1, "legend_color": 3},
    "checked": {
      "peak_labels_checked": 12, "hkl_labels_checked": 0,
      "card_labels_checked": 4, "sample_labels_checked": 4,
      "legend_swatches_checked": 3, "curves_checked": 4, "curves_unchanged": 4
    }
  },
  "issues": [
    {
      "id": "I-01",
      "type": "peak_label",
      "category": "peak_label",
      "element": {"tag": "text", "id": null, "class": "peak-label", "text": "30.0° (101)"},
      "element_tag": "text", "element_id": null,
      "before": "30.0° (101)", "after": "25.3° (101)",
      "expected": "25.3", "peak_position": 25.3, "sample": "Sample A", "panel": 0,
      "issue": "peak_label: 30.0° (101) -> 25.3° (101)",
      "problem": "peak_label", "fix": "set to 25.3° (101)",
      "evidence": "data.json nearest data peak by x position (x=161.8px -> 2θ≈25.30°): 2θ=25.300; old label 30.0 differed",
      "fixed": true, "status": "fixed"
    }
  ],
  "unresolved": [],
  "audit": {"peak_labels_checked": 12, "card_labels_checked": 4, "sample_labels_checked": 4,
             "legend_swatches_checked": 3, "curves_checked": 4, "curves_unchanged": 4,
             "correct_labels": [{"type": "peak_label", "text": "37.8° (004)"}]},
  "checks": {
    "svg_exists": true, "svg_parseable": true, "png_reexported": true,
    "png_matches_fixed_svg": "re-exported from fixed figure.svg via tools/svg2png.py",
    "curves_unchanged": true, "issues_count": 11, "unresolved_count": 0
  },
  "calibration": {
    "0": {"a": 6.0, "b": 10.0, "method": "x-tick fit", "residual_px": 0.0,
          "ticks": [10.0, 20.0, 30.0, 40.0, 50.0, 60.0, 70.0, 80.0]},
    "1": {"a": 6.0, "b": 710.0, "method": "x-tick fit", "residual_px": 0.0, "ticks": ["..."]}
  },
  "panel_mapping": {"svg_panels": 2, "truth_panels": 2, "map": [0, 1],
                    "split_axis": "x", "split_value": 621.92, "mode": "panel-group"},
  "truth_summary": {
    "samples": [{"name": "Sample A", "color": "#1f77b4",
                 "peaks": [25.3, 37.8, 48.0], "hkl": ["101", "004", "200"],
                 "card": "PDF#78-1234"}],
    "cards": [{"code": "PDF#78-1234", "n_peaks": 3}],
    "panels": [{"id": "a", "n_samples": 2, "xlim": [10.0, 80.0], "xticks": ["..."]}],
    "raw_keys": ["case_id", "figure", "samples", "cards", "panels"]
  },
  "generated_at": "2026-12-19T03:00:00Z"
}
```

**issue type**：`peak_label`、`hkl_label`、`card_number`、`sample_name`、`legend_color`、
`curve_color`。每条 issue 含 `before`/`after`/`expected`/`evidence`/`fixed`/`status`，
`element` 记录原元素 tag/id/class/text；`before/after` 是文本内容（颜色类 issue 为旧/新色值）。

`unresolved[]` 每项：`type`、`text`、`panel`、`reason`、必要时 `x_px`/`x_two_theta`/`sample`/`curve`。
`audit` 记录检查数量与正确标签样本（用于证明"找全"与"没有误报"）。

## 3. result.json

```json
{
  "case_id": "SYN-S01-XRD",
  "status": "completed",
  "figure": "figure.svg",
  "figure_svg": "figure.svg",
  "figure_png": "figure.png",
  "issues_json": "issues.json",
  "outputs": ["figure.svg", "issues.json", "result.json", "figure.png"],
  "absolute_paths": {"figure.svg": "/app/output/figure.svg", "figure.png": "/app/output/figure.png",
                     "issues.json": "/app/output/issues.json", "result.json": "/app/output/result.json"},
  "issue_count": 11, "fixed_count": 11, "unresolved_count": 0,
  "issues_summary": {"total": 11, "fixed": 11, "unresolved": 0, "by_type": {"...": 0}},
  "by_type": {"peak_label": 2, "hkl_label": 2, "card_number": 3, "sample_name": 1, "legend_color": 3},
  "curves_unchanged": true,
  "png_reexported": true, "png_backend": "tools/svg2png.py",
  "checked": {"peak_labels_checked": 12, "card_labels_checked": 4, "sample_labels_checked": 4,
              "legend_swatches_checked": 3, "curves_checked": 4, "curves_unchanged": 4},
  "calibration": {"0": {"...": "..."}, "1": {"...": "..."}},
  "warnings": [],
  "output_contract": {"...": "..."}, "contract_field_map": {"...": "..."},
  "started_at": "...", "finished_at": "..."
}
```

- 失败时：`status:"failed"`、`error`、`traceback`（尾）、`outputs:[]`，仍保留
  `case_id`、`figure_svg`/`figure_png` 路径名与输入包路径；`issues.json` 也会写出（带 error）。
- 若 `/input/case.json`（或包内/上级 `case.json`）有 `output_contract`，每个字段都会写入
  `result.json`：`issues`→`issues.json`、`result`→`result.json`、`png`→`figure.png`、
  `svg/figure/output`→`figure.svg`；契约里明确给出的相对路径优先。

## 4. 如何独立核对

```bash
python3 - <<'PY'
import json, xml.etree.ElementTree as ET
r = json.load(open("/app/output/result.json"))
assert r["status"] == "completed"
ET.parse("/app/output/figure.svg")                 # XML 合法
i = json.load(open("/app/output/issues.json"))
assert i["summary"]["total"] == len(i["issues"])
assert all(x["fixed"] and (x["before"] != x["after"]) for x in i["issues"])
print(r["by_type"], r["curves_unchanged"], r["png_reexported"])
PY
```

1. **曲线不变**：对比原/新 SVG 中所有 `<path>` 的 `d`（按 id 或顺序）——应完全一致；
   比较只发生在文本内容与颜色属性上。
2. **修复内容**：`issues` 的 `before→after` 与 data.json 一致；`expected` 可在 data 中找到
   （峰位/hkl/卡号/样品名）。
3. **找全**：`audit` 检查计数 = 图稿中对应类型元素数量（峰位标签、卡片、图例条目）；
   `unresolved` 为空或已人工核对。
4. **矢量/位图一致**：`figure.png` 的修改时间晚于修复后的 `figure.svg`，且由
   `tools/svg2png.py` 对修复后 SVG 重新生成（`png_backend` 记录；不是复制原 PNG）。
5. **没有误改**：干净模板应产生 0 issues（自检 case 2），文本与曲线保持不变。
