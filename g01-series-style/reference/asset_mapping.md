# 素材映射（assets_map.json）与占位约定

## 1. 输入长什么样

`assets_map.json` 的形态在本 family 中未完全公开；`scripts/assets.py` 兼容以下写法（任选其一）：

```json
{"sample_tube": "sample_tube.svg", "incubator": "incubator.svg"}
```
```json
{"objects": {
   "sample_tube": {"asset": "sample_tube.svg", "label": "样本管", "target_figure": "series_a", "count": 2},
   "incubator":   {"asset": "incubator.svg",  "label": "培养箱", "target_figure": "series_b"}
 }}
```
```json
[{"object": "sample_tube", "asset": "sample_tube.svg", "figure": "series_a"}]
```
```json
{"assets": [{"name": "sample_tube", "file": "sample_tube.svg", "placement": {"x": 40, "y": 220}}]}
```

解析后统一为：

```json
{"object": "sample_tube", "asset": "assets/sample_tube.svg", "label": "样本管",
 "target_figure": "series_a", "count": 2, "placement": null, "missing": false, "raw_path": "objects.sample_tube"}
```

- `object`：对象标识（父键优先；`label` 只作标签，不替代对象 id）。
- `asset`：素材文件（按文件名/stem 匹配 `/input` 下已发现的素材；缺失标 `missing`）。
- `target_figure`：`series_a` / `series_a.svg` 都接受（内部统一为 stem）。
- `count`：最少出现次数（默认 1）；不足时在占位组内并排复制（`duplicated_for_count`）。
- `placement`（可选）：`{x,y,width,height,scale}`——目前作为记录保留；匹配仍以图中占位为准。
- 解析不到任何条目但存在素材文件时，退回「素材文件名 = 对象名」并在 `asset_map_notes` 说明。

## 2. 图里怎么"找占位"（按优先级）

`apply_style.py` 在每张图里对每个映射对象找**最佳匹配元素**：

| 匹配依据 | 例子 | 分数 |
|---|---|---|
| `data-object` 等含对象名 | `<g data-object="sample_tube">` | 100 |
| `id` 含对象名/素材名 | `<g id="obj-sample-tube">`、`<rect id="incubator-icon">` | 95 |
| `class`/`aria-label`/`inkscape:label`/其它 `data-*` | `class="asset-sample-tube"` | 80 |
| 元素文字 = 对象标签/键 | `<text>Sample tube</text>`、`<text>样本管</text>` | 55 |
| 文字包含对象词 | `<text>Add sample tube here</text>` | 40 |

对象词的来源：object、label、asset 文件名、asset stem 及其拆分词（长度 ≥3）。
匹配是**双向包含**（"obj-sample-tube" 含 "sample-tube"）。

## 3. 替换方式

| 占位元素 | 动作 | 备注 |
|---|---|---|
| `<g id="obj-sample-tube">…</g>` | 保留组 id/transform 与组内 `<text>`；把图形子元素替换成按原图形 bbox 等比缩放居中的素材 | `replaced_group_children` |
| `<rect x y width height>` | 按 rect 框等比缩放居中替换 | `replaced_rect` |
| `<use href="#…">` | 在 x,y 处放素材 | `replaced_use` |
| `<text>`（标签） | 保留标签，在标签上方插素材（≤36px 高） | `inserted_icon_above_label` |
| 其它 shape | 按元素 bbox 替换 | `replaced_shape` |
| 无任何占位 | 目标图（或第一张图）底部图标条；不够空间时扩展画布 | `appended_in_strip`，触发 `W_CANVAS_CHANGED` |

素材内容：`<svg>` 的子元素克隆进输出（跳过 title/desc/metadata/style；`<defs>` 并入并给 id 加
`asset_<stem>_` 前缀、重写 `url(#…)`/`href="#…"`）；`<image>` 素材（png/jpg）转 data URI。
包装组带 `data-asset="<素材相对路径>" data-object="<对象>"`，便于 finalize 统计与评审定位。
素材自身颜色/字体/字号/线宽同样按 `style_config` 归一。

## 4. 推荐占位约定（给未来新增图稿）

```xml
<g id="obj-sample-tube" data-object="sample_tube" transform="translate(40,220)">
  <rect x="0" y="0" width="72" height="72" rx="8" fill="#F2F6FA" stroke="#7F7F7F"/>
</g>
<text x="76" y="315" font-family="DejaVu Sans" font-size="14" fill="#333333">样本管</text>
```

- 对象 id 用 `obj-<slug>` 或 `data-object="<object>"`；素材文件名尽量与对象名一致。
- 标签放在占位组外（或组内 `<text>`，替换时会保留）。
- 新图用 `upsert_figure.py` 接入时，同一 `assets_map`（去掉 `target_figure` 限制或改为新图名）
  可直接复用；否则新图的占位不会命中映射了旧目标图的对象。

## 5. `asset_mapping.json`（输出，可复用）

```json
{"case_id": "...", "source_file": "assets_map.json",
 "entries": [{"object": "sample_tube", "asset": "assets/sample_tube.svg", "label": "样本管",
              "target_figure": "series_a", "count": 2, "instances_by_figure": {"series_a": 2},
              "total": 2, "satisfied": true}],
 "unplaced": [], "notes": [],
 "how_to_reuse": "…", "placeholder_convention_suggestion": {…}}
```

`E_ASSET_NOT_USED` 的判定：`target_figure` 存在 → 该图实例数 ≥ `count`；否则所有图合计 ≥ `count`。
`W_ASSET_MISSING_FILE`：`assets_map` 引用的文件在 `/input` 找不到（不伪造素材）。
