# 边界、异常与诚实交付

## 1. 只依据包内材料

- 只解析 `organizer_supplied_scope.required_actual_image_files` 列出的图片与
  `required_literal_source_table_ids` 指向的原表；材料里没有的图/表/数值不补造。
- 论文文字里只出现图注、没有给像素的图：列入 `unprovided_figures[]`（图号 + 原因），
  `uncertainties` 也写一句；**不构造**其点、轴、误差线、比例尺。
- 示例文件（`examples/`）是演示用的合成材料，不是正式案例答案，不照抄数字/结论。
- 不联网补写；不凭领域标签（旧标签可能错误）猜图片内容——以实际文件为准。

## 2. 三维标签（材料修订 v2 精神）

- 案例可能更正过领域/图型标签：**以实际图片和 material.json 为准**；任务说明里的旧标签不
  用来推断图型。
- 「必做对象」= 清单内图片 + material.json 内全部字面表；不要把「原论文其它未给图」
  当成必须补齐的任务，也不要因此把状态写成 `partial` 暗示任务缺项（缺像素的图列为缺口即可）。

## 3. 异常处置

| 情况 | 处置 |
|---|---|
| 图片 sha256 与 scope 不符 | `discover_input.py` 退出码 2 并列出问题；在 `uncertainties` 记录，状态 `partial`；核实用哪一版 |
| 图片缺失/打不开 | 记录缺口，不造内容；该图不写 `figures[]` 条目（写了会被校验拒绝）；状态 `partial` |
| 图片格式无法解码（非 PNG 且无 Pillow） | `probe_env` 报 `image_decode` 路由；用运行时图像工具查看或转换到 work，再读；不猜 |
| 分辨率低/曲线重叠/过曝/图例缺失 | 在 `limitations`/`uncertainties` 写清；只读可靠部分；无法读 → `cannot_determine` |
| 坐标轴未标单位 | `unit=""`、`unit_status="not_stated"`、`note` 说明、进 `uncertainties`；不当无量纲 |
| 对数轴/双轴 | 用 `calibrate.py --scale log` / 分别记录 `y` 与 `y2`；不把对数轴按线性读 |
| 原表 id 找不到 | `tables.py` 报 MISSING；不发明表；`uncertainties` 记录；状态 `partial` |
| 原表为无结构化行的对象 | 用 `literal_text` 逐字摘 `flat_text`（校验子串）；不改写表格 |
| 表内数字/表头冲突或单位异常 | 逐字保留并在 `uncertainties` 记录；不擅自改表/换列 |
| 输入不是 case.json 结构 | `discover_input.py` 会尽量从嵌套键找 scope；找不到时读 `task.md` 与材料，按通用字段处理并在 `uncertainties` 说明 |
| 超长/多图 | 先 `inspect`/`stats`/`crop` 找感兴趣区域，逐图写；预算内先交已读部分（`status=partial`）再补 |
| 重复运行 | 确定性脚本；同图同读数；`crop` 等中间文件只写 work |

## 4. 读数纪律

- 每个数值都要能回放：`evidence.method` + `evidence.location`（面板、刻度、像素区域）。
  用像素标定时，把刻度像素/数值、目标像素写进 `note` 或报告，方便他人用 `calibrate.py` 复算。
- 不把字形/标签当真实峰形；不把颜色差异当统计显著；不把示意图的箭头当测量结果。
- 误差线类型不确定时不要默认 SD；显著性标记只记录符号与图注说明，不替作者算 p 值。
- 数值精度按图上可读精度；像素换算标近似与 ± 范围。

## 5. 报告与文件

- 所有交付物为 UTF-8 文本（`.md/.json/.txt`）；**不得**把 PNG/PDF/DOCX 放进 `/app/output`；
  裁剪/放大图只写 `/app/work`。
- `reading_report.md` 必须能独立复核：覆盖表（哪些必做图/表已解析）、每图结构化读数、
  字面表、claims 表、缺口、不确定性、运行记录。
- 不写凭证、不写未核实的作者/机构信息；不输出预置答案。
