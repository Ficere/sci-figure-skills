# edit_spec.json（G03 局部编辑清单）

所有坐标都是**底图（选中的版本）的像素坐标**，格式 `[x0, y0, x1, y1]`（右/下边界不含）
或 `{"x","y","w","h"}`。`/app/work/edit_spec.json`：

```json
{
  "base": "reference.png",
  "ops": [
    {"type": "recolor", "bbox": [140, 210, 460, 430],
     "mode": "not_background", "new_color": "#2E86C1", "tolerance": 40,
     "preserve_shading": true},
    {"type": "text", "bbox": [560, 600, 840, 700],
     "text": "MMPs", "align": "center"},
    {"type": "paste", "bbox": [1000, 300, 1200, 500],
     "asset": "/input/badge_new.png", "fit": "contain", "feather": 2},
    {"type": "replace_region", "bbox": [900, 600, 1200, 800],
     "image": "/app/work/generated_region.png", "feather": 4}
  ],
  "protect": [{"bbox": [880, 200, 1220, 440]}]
}
```

## 操作类型

| type | 作用 | 关键字段 |
|---|---|---|
| `recolor` | 改变区域内对象颜色 | `new_color`；`mode`: `not_background`（默认，选非背景像素）/`color`（选 `target_color` 附近）/`all`；`background` 显式背景色；`tolerance`（默认 28）；`preserve_shading`（默认 true，保留抗锯齿与明暗）；`mask`（可选，本地图白=改） |
| `text` | 擦掉旧文字并写新文字 | `text`；`bbox` 紧贴旧文字（可含少量背景）；`font_size`（不给则按旧文字墨迹高度自动匹配）；`font`；`text_color`（默认取旧文字颜色）；`background`（默认自动取区域内最常见色）；`align`: center/left/right |
| `box` | 纯色覆盖矩形 | `fill` |
| `paste` | 把替换素材贴入 | `asset`；`fit`: contain（默认）/cover；`feather` |
| `replace_region` | 用一张"只改目标区域"的新图覆盖（区域或 mask） | `image`；`mask`（全图 L，白=替换）；`feather`（羽化像素） |

`protect` 里的矩形在全部 op 之后从底图恢复，保证不被误改。

## 选 op 的判断规则

- 改**颜色** → `recolor`。bbox 要把对象**连同一点周围背景**框进去（`not_background` 才能
  正确估计背景）；若 bbox 只能紧贴对象，则用 `mode: "color"` + `target_color` 指定要改的颜色。
- 改**文字** → `text`。bbox 紧贴文字；若文字在彩色卡片上，自动背景取区域众数色即卡片色。
- 换**图例/徽标/贴图** → 有现成素材用 `paste`；素材需按区域裁切时先裁好再用 `paste`（`cover`）。
- 目标对象的改法无法用上述像素操作完成（复杂材质/形状/立体渲染）→ 用运行时**图像编辑/
  生图工具**只生成"目标区域"的新版本，再把它（或全图生成结果）交给 `replace_region`
  合成：其余像素仍来自底图，满足"局部修改+保护"。
- 改**多个**对象：多个 op 按顺序执行；`bbox` 尽量互不重叠。

## 坐标从哪来

1. 用看图能力读 `base` 图（或它的缩略图），量出目标对象/文字的像素框；`inspect_image.py`
   可给出原图尺寸（常见 2k–4k 宽）。
2. 有 OCR（`inspect_image.py --ocr`）时直接用 token 的 `bbox`。
3. 模型看不清时：可先写一个粗 bbox 试跑（`apply_local_edit.py` 输出 `changed_bbox`
   并会保存 diff），对照 `before_after.png` 微调；也可用 `box`/`text` 小范围试错。
4. 保护范围来自 `task.md`/`capability_scope.json`（例如"不要改坐标轴、图例其他项"），
   把关键区域写进 `protect`。

## 自检（脚本自动）

- 所有 op **之外**的像素与底图逐像素相同（`outside_ops_changed_pixels = 0`）。
- `protect` 区域像素不变（`protected_changed_pixels = 0`）。
- 输出尺寸 = 底图尺寸（`size_preserved = true`）。
- 改动像素数 > 0（否则说明没有任何修改）。
- `before_after.png` 两张面板同高、左前右后。
