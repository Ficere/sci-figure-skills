# canonical.json 内容模型（G02）

`draw_relation_figure.py` 只认这一份模型，图的全部内容都来自它。先让
`read_case.py --suggest-canonical` 给出启发式草稿，再**逐项核对/补全**后保存为
`/app/work/canonical.json`。

```json
{
  "schema": "sci-fig-canonical-v1",
  "case_id": "G02-R01",
  "title": "可选：图题（原图没有标题就不写，不要编）",
  "layout": {
    "orientation": "portrait",
    "max_dimension_px": 2400,
    "use_hints": false
  },
  "nodes": [
    {"id": "T", "label": "TFEE", "group": "trigger"},
    {"id": "A", "label": "受体 A", "sublabel": "可选第二行", "shape": "roundrect"}
  ],
  "edges": [
    {"source": "T", "target": "A", "label": "activates", "style": "arrow"},
    {"source": "B", "target": "C", "label": "抑制", "style": "inhibit"}
  ],
  "annotations": ["可选：图注/说明，通常留空"]
}
```

## 字段规则

- `layout.orientation`：只能是 `portrait`（竖版，高度 > 宽度）或 `landscape`（横版，宽度 > 高度）。
  从哪里读：`task.md` / `capability_scope.json` 里的「竖版/竖排/portrait/vertical」或
  「横版/横排/landscape/horizontal」。要求不明确时用原图方向（`inspect_image.py` 的
  `orientation`），并在 `changes.md` 里写明这是默认选择。
- `layout.max_dimension_px`：最终长边像素，默认 2400；一般不用改。
- `nodes[].id`：唯一、稳定；`edges[].source/target` 必须引用它。
- `nodes[].label`：**原样**使用输入给出的标签（含大小写、上下标写法、希腊字母）。
  不得缩写、改写、删除；标签里确实需要换行时用 `\n`，不要靠删词来排版。
- `nodes[].group`：可选，同组同色；用于让图更易读（不改变内容）。
- `nodes[].shape`：`roundrect`（默认）/ `rect` / `ellipse` / `diamond` / `plain`。
- `edges[].style`：`arrow`（默认，→）/ `inhibit`（⊣）/ `dashed`（虚线箭头）/
  `both`（双向）/ `none`（无箭头连线）。`relations.json` 的含义字段写出「抑制/阻断/
  inhibit/suppress」时用 `inhibit`；写「双向/互作/bidirectional」时用 `both`。
- `edges[].label`：输入给出的含义/关系词；没有就留空，不要自创。
- **保持原排布**：若案例要求「不改变原有布局，只修箭头」，给每个节点加
  `layer`（第几行/列，从 0 起）与 `order`（同层从左到右/从上到下的次序），并把
  `layout.use_hints` 设为 `true`。这样只按原相对位置重绘，不做分层重排。

## 完整性铁律

画之前做一遍「输入清单 → canonical」的对账：

1. `relations.json` 里的每个节点 id、每条关系（含方向、含义）都能在 canonical 中找到；
2. 节点标签与 `original.png` 中可见的标签一致（用看图工具或 OCR 核对）；
3. `capability_scope.json` 里标注「不得改动」的内容也都放进了模型；
4. 对账发现输入本身矛盾（例如两份 JSON 的关系方向相反）时，不擅自裁决：
   在 `changes.md` 的「限制/待确认」里如实记录，并以 `relations.json` 为准。

## 自检

```bash
python3 /skills/weekly-skill/scripts/validate_canonical.py --canonical /app/work/canonical.json
```

`RESULT: PASS` 才进入渲染；有 `ERROR` 先修模型，不要用占位标签。
