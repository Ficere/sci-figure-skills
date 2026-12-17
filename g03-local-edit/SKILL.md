---
name: figure-local-edit-version-guard
description: 对科研插图的指定对象做局部修改（改色/材质/形状/替换素材/改文字），并用像素级保护与版本账本保证其余区域不变、连续多轮不丢已确认修改；适用于输入含原图/候选版本、修改要求、保护范围和底图版本的场景（局部修改、局部替换、图例替换、连续版本保护、local image edit）。
---

# 科研插图局部修改与连续版本保护

只改指定的那一块，其他像素一个都不动；每一轮都基于指定版本，并留下可追溯的版本账本。
做法：**先确认底图版本 → 写精确的局部编辑清单（bbox/操作类型）→ 像素级合成并硬断言
"操作区域外零改动" → 生成前后对照与版本记录**。

## 何时使用

触发示例：「把图例里的这个色块换成蓝色」「只改这个对象的材质/形状/替换素材」
「基于 v1 版本改，不要用最新版」「第二轮继续改，保留上一轮已确认的修改」。
反例：整图重排/箭头校正（G02）；成组文字的中英双语排版（G04）；要重新做科学推断。

## 不变量

1. **底图版本必须是指定的那个**：以 `versions.json` / `task.md` / `capability_scope.json`
   为准，记录文件 + sha256；不默认用 current。
2. **只改指定区域**：所有编辑限定在 op 的 bbox/mask 内；操作区域之外的像素与底图**逐像素
   相同**（脚本硬断言），`protect` 区域额外从底图恢复。
3. **继承不覆盖**：本轮在所选底图上增量修改，保留此前已确认的修改；版本账本追加记录。
4. **不编造**：不改原图没有的实验细节；素材来自输入或用户指定；目标看不清就如实说明。
5. **交付真实产物**：`figure.png`（与底图同尺寸）+ `before_after.png` + `changes.md` +
   满足 `output_contract` 的 `result.json`。

## 运行契约

- 输入：`/input/case.json`、`/input/task.md`、`/input/versions.json`、`/input/*.png`
  （current/reference/资产）、`/input/capability_scope.json`。
- 输出到 `/app/output/`：通常 `figure.png`、`before_after.png`、`changes.md`，外加 `result.json`。
- 工作目录 `/app/work`；Skill 目录 `/skills/weekly-skill`。
- `result.json` 字段用契约中的相对路径；绝对路径放 `absolute_paths`。

## 工作流

### Step 0 — 环境

```bash
SKILL=/skills/weekly-skill; W=/app/work; O=/app/output; mkdir -p "$W" "$O"
python3 "$SKILL/scripts/probe_env.py" --work "$W"
```

本 Skill 需要 Python 3 + Pillow + numpy（像素级编辑用）；缺失时见文末降级。

### Step 1 — 读题 + 看清所有版本

```bash
python3 "$SKILL/scripts/read_case.py" --input /input --work "$W"
python3 "$SKILL/scripts/inspect_image.py" --image /input/current.png --out "$W/current_report.json"
```

- 完整读 `/input/task.md`、`/input/capability_scope.json`、`/input/versions.json`。
- 用看图能力比对候选图；有 `--diff-with` 可算像素差（`inspect_image.py --diff-with`）。

### Step 2 — 确认本轮底图（不可跳）

```bash
python3 "$SKILL/scripts/resolve_versions.py" --input /input --work "$W"
```

- 成功：`versions_report.json` 里有 `base.file/sha256` 与选择依据。
- 若退出码 2（证据不唯一）：读 `task.md` 后显式指定：
  `... --base-file reference.png` 或 `--base-version v1`。
- **不要用 current.png 代替指定历史版本**；若 task 说"基于历史版本"，就是用历史版本。

### Step 3 — 定位目标并写 edit_spec.json

- 在**所选底图**上量出目标对象/文字的像素框（用看图能力、OCR 或局部试跑微调）。
- 按 `reference/edit_spec.md` 写 `/app/work/edit_spec.json`：
  - 改色 → `recolor`（`mode: not_background`，bbox 含一点背景；或 `mode: color` + `target_color`）；
  - 改文字 → `text`（新文本逐字来自输入；字号默认自动匹配旧墨迹高度）；
  - 换素材 → `paste`（`asset` 用输入资产）；复杂区域重绘 → `replace_region` + mask；
  - 把 task 里的保护范围写进 `protect`。
- 坐标统一用底图像素；宁可先用粗框试跑，也不要一次写大框把邻域全盖住。

### Step 4 — 合成并复核

```bash
python3 "$SKILL/scripts/apply_local_edit.py" --base "/input/<底图文件>" \
  --spec "$W/edit_spec.json" --out "$O/figure.png" --report "$W/edit_report.json" \
  --work "$W" --input /input
python3 "$SKILL/scripts/inspect_image.py" --image "$O/figure.png" \
  --diff-with "/input/<底图文件>" --out "$W/figure_diff.json"
```

- 必须看到 `outside_ops_changed_pixels: 0` 与 `protected_changed_pixels: 0`。
- 打开 `$O/figure.png` 看局部效果：是否改对、是否自然、有没有误伤。
  不理想就改 `edit_spec.json` 重跑（不要直接改 PNG）。
- 若目标对象必须用生图/图像编辑工具才能改好：让工具只产出目标区域的新图，存到
  `/app/work/generated_region.png`，用 `replace_region`（有 mask 用 mask，否则 bbox +
  `feather`）合成；其余像素仍来自底图。

### Step 5 — 前后对照 + 修改记录 + 门禁

```bash
python3 "$SKILL/scripts/make_before_after.py" \
  --before "/input/<底图文件>" --after "$O/figure.png" --out "$O/before_after.png" \
  --caption "本轮局部修改前后对照" --report "$W/comparison_report.json"
python3 "$SKILL/scripts/finalize.py" --input /input --work "$W" --output "$O"
```

- 可写 `$W/changes_spec.json`（`summary`/`edits_notes`/`preserved`/`limitations`）让
  `changes.md` 更具体；不写也会由脚本从报告生成结构化记录。
- `finalize.py` 打印 `RESULT: PASS` 才算交付；它还会把本轮追加进
  `$W/round_ledger.json`（版本账本：底图 sha → 输出 sha → 改动像素）。

### Step 6 — 收尾

- `ls -l "$O"` 对照 `output_contract`；只放契约要求的产物。
- 可选：`python3 "$SKILL/scripts/selfcheck.py" --work "$W"` 用合成样例验证环境与链路。

## 多轮 / 版本保护规则

- 每一轮都用**当轮指定的底图**；如果本轮底图就是上一轮输出，`resolve_versions.py` 会
  把它解析为文件并记录 sha；`round_ledger.json` 追加一条，历史不改写。
- 绝不把"最新/current"当默认底图；冲突时以 `task.md` 的文字优先，并在 `changes.md`
  写明选择与理由。
- 若发现指令与 `versions.json` 冲突：不擅自裁决，按 task.md 执行并在限制里记录。

## 降级（缺少 Pillow/numpy 时）

- 没有 numpy：`recolor` 无法运行；改用运行时图像编辑工具生成目标区域，再用
  `replace_region`（若连 numpy 也没有，需要人工按 mask 合成不了——如实报告，不要伪造）。
- 没有图像编辑工具也没有 Pillow：无法产出合规图稿，必须如实说明缺少运行时能力，
  不得提交假图或预置结果。

## 常见坑

- `recolor` 的 bbox 太小只包住对象 → `not_background` 会把背景估成对象色；加一点背景或
  改用 `target_color`。
- `text` 的 bbox 太大包含其他图形 → 自动背景取错；bbox 紧贴文字，或显式 `background`。
- 直接把整张 `current.png` 当底图 → 前几轮已确认的修改可能丢失（C 评分点直接失分）。
- 只改局部却把 `figure.png` 另存并重新压缩 → 未改区域像素也变了；必须用
  `apply_local_edit.py` 输出（同尺寸、无重编码损失之外的改动）。
- 不要把 `before_after.png` 当成 `figure.png`；对照图是两张面板。

## 文件分工

| 文件 | 作用 |
|---|---|
| `scripts/probe_env.py` | 探测 Pillow/numpy/字体/OCR/外部工具 |
| `scripts/read_case.py` | 校验输入哈希、汇总 JSON 与 task |
| `scripts/inspect_image.py` | 图像尺寸/背景/主色/OCR/两图差异 |
| `scripts/resolve_versions.py` | 版本标签↔文件映射、选底图并写 `versions_report.json` |
| `scripts/apply_local_edit.py` | recolor/text/box/paste/replace_region + 像素保护硬断言 |
| `scripts/make_before_after.py` | 生成左右对照 PNG |
| `scripts/finalize.py` | `changes.md` + `result.json` + 门禁 + 版本账本 |
| `scripts/selfcheck.py` | 合成样例端到端自检 |
| `scripts/figlib.py` | 字体/绘图/IO 公共库 |
| `reference/*.md` | 输入契约、edit_spec 说明、逐条质量清单 |

## 限制

- 像素操作适合"对象颜色/文字/素材替换"这类局部改；复杂的形状/材质重构需借助运行时
  图像编辑工具生成区域后再合成。
- 目标框坐标需要从图里读出来（看图/OCR/试跑微调）；没有视觉也没有 OCR 时只能依赖输入
  JSON 中给出的位置说明。
- 不负责成组文字的中英双语排版（G04）；不做整图重排（G02）。
