# SUBMISSION — 科研绘图 G03｜局部修改与连续版本保护

## 好任务

**面向的场景**：科研插图只需要改动一个对象（颜色、材质、形状、替换素材或图例文字），
其他区域必须保持原样；并且经常是连续多轮修改，每轮都要选对底图、保留之前已确认的结果。
典型输入：原图/多个候选版本（`current.png`、`reference.png` 等）、`versions.json`
（版本链与本轮底图）、`task.md`（改哪里、怎么改、保护范围）、可能的替换素材；
期望产出：修改后的图稿、修改前后对照、修改记录（含底图版本与改动范围）。

**为什么值得做**：局部改图最常见的失败不是"没改对"，而是"其他地方跟着变了"、或者
第二轮拿错底图像把上一轮成果弄丢。把"选版 → 定位 → 局部合成 → 像素级保护 → 版本账本"
固化成流程，才能让 AI 改图可控、可复核、可追溯。

**明确不处理**：不负责整图重排/箭头校正（G02）；不处理成组文字的中英双语排版（G04）；
不发现新的科学结论、不凭空恢复原图没有的实验细节。

## 好作品

- **入口 `SKILL.md`**：frontmatter 的 `name`/`description`；正文给出不变量、运行契约、
  Step 0–6 工作流、多轮/版本保护规则、降级与常见坑。
- **版本先行**：`resolve_versions.py` 读 `versions.json`/`task.md`/`capability_scope.json`，
  把版本标签映射到文件并计算 sha256；证据不唯一时以退出码 2 拒绝猜测，要求显式
  `--base-file/--base-version`；输出 `versions_report.json`（底图 + 依据）。
- **局部编辑清单** `edit_spec.json`（`reference/edit_spec.md`）：`recolor`（HSV 式投影
  保明暗/抗锯齿）、`text`（擦墨迹 + 按旧字高匹配字号）、`box`、`paste`、`replace_region`
  （可接运行时生图/图像编辑工具产出的目标区域，按 mask/bbox 羽化合成）。
- **像素级硬保证** `apply_local_edit.py`：只在 op 的 bbox/mask 内改；`protect` 区域从底图
  恢复；脚本断言 `outside_ops_changed_pixels == 0`、`protected_changed_pixels == 0`、
  `size_preserved == true`；输出 `edit_report.json`（底图/输出 sha、改动像素、包围盒）。
- **连续版本保护**：`finalize.py` 把每轮底图 sha → 输出 sha → 改动像素追加到
  `round_ledger.json`（只追加不改写），`changes.md` 展示已确认轮次。
- **交付**：`make_before_after.py` 生成左前右后、同高同尺度的对照图；`finalize.py` 写
  `changes.md` + `result.json` 并做门禁；`selfcheck.py` 用合成样例跑通全链路。
- **复用**：无任何案例硬编码；换案例只改版本映射与 `edit_spec.json`。

## 好效果

**实际做过的验证**（本地、合成自备样例，不涉及平台隐藏案例）：

1. `scripts/selfcheck.py`：造一张 1400×900 的"历史版本"图（含红色图例块、待改文字
   `MAPs`、受保护蓝色椭圆）和一张无关的 `current.png` 干扰图；`versions.json` 指定本轮
   底图为 `v1 = reference.png`，`task.md` 也要求基于历史版本。
2. 运行 `resolve_versions.py` → 自动选中 `reference.png`（`confidence: explicit`，
   依据 `versions.json/base_for_this_round='v1'`），没有误选 current。
3. 运行 `apply_local_edit.py`（1×recolor + 2×text + 1 个 protect）：`RESULT: PASS`；
   `outside_ops_changed_pixels = 0`、`protected_changed_pixels = 0`、尺寸保持 1400×900，
   改动 64146 px（5.09%），连续运行两次 PNG 的 sha256 完全一致（确定性）。
4. 人工目视 `figure.png`/`before_after.png`：红块→蓝且保留边缘抗锯齿；`MAPs`→`MMPs`
   字号与旧字协调；受保护椭圆与背景完全不变；对照图 2914×1097（两个 1400×900 面板，
   左"修改前"/右"修改后"）。
5. `finalize.py` → `RESULT: PASS`；`result.json` 含 `case_id` 与 `figure`/`comparison`/
   `changes` 三字段；`round_ledger.json` 追加第 1 轮记录（底图 sha → 输出 sha）。

**尚未验证 / 限制**：

- 未在平台隐藏案例上运行（隐藏的 `versions.json`/原图不入包），也未在目标 Docker 镜像
  实跑；本地用 Python 3.12 + Pillow + numpy 验证。
- `recolor`/`text` 依赖从图里读目标坐标；无视觉、无 OCR、输入又没给坐标时，需要试跑
  微调 bbox，可能多花几步。
- 复杂材质/形状/立体替换需要运行时图像编辑工具先产出目标区域，再用 `replace_region`
  合成；该路径未在本地真实图像编辑工具上验证。
- 不含整图重排与双语排版能力（分别由 G02/G04 的 Skill 处理）。
