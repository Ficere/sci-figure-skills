# 质量清单（G03）— 逐条对照题面评分维度

## A. 指定的部分是否改好（评分点 1）

- [ ] 目标对象/区域的修改（颜色、材质、形状、替换素材、文字）与 `task.md` 要求一致。
- [ ] `edit_spec.json` 的 bbox 确实框住目标对象，且 `edit_report.json` 的 `changed_bbox`
      落在目标附近，没有漏改/错改。
- [ ] 需要时用 `recolor` 的 `preserve_shading` 保留明暗与抗锯齿边缘，看不出补丁块。
- [ ] `text` 新字内容的语言、拼写、大小写、单位与输入给定文本完全一致；新字号与旧字
      视觉比例协调（脚本默认按旧墨迹高度匹配）。

## B. 不该改的地方是否保持原样（评分点 2）

- [ ] `edit_report.json`：`outside_ops_changed_pixels == 0`（脚本硬断言）。
- [ ] `protected_changed_pixels == 0`；`task.md` 指定的保护范围都已写入 `protect`。
- [ ] 背景、其他对象、图例其他项、坐标/标注未被误伤；`before_after.png` 左/右对照可见。
- [ ] 颜色改动处没有把相邻对象一起改色（看 `changed_bbox` 与前后对照）。

## C. 是否保留前几轮已确认的修改（评分点 3）

- [ ] 底图按 `versions.json` / `task.md` 指定的**历史版本**选择；`versions_report.json`
      有 `reason` + sha256，`edit_report.base.sha256` 与之一致。
- [ ] 本轮只在所选底图上增量修改；没有用错版本（如误用 current.png）。
- [ ] `round_ledger.json` 记录每一轮的底图、输出 sha256、改动像素；后续轮次可追溯。
- [ ] 若 task 提到"此前已确认的修改"，确认它们在所选底图里已存在且未被回退。

## D. 修改效果和交付文件是否符合要求（评分点 4）

- [ ] 局部视觉融合自然（无硬边矩形补丁；必要时用 `feather` 或 `replace_region` + mask）。
- [ ] `/app/output/figure.png`（与底图同尺寸、合法非空白 PNG）、`before_after.png`
      （左前右后、同尺度带标签）、`changes.md`、`result.json` 齐全。
- [ ] `result.json` 含 `case_id` 与 `output_contract` 全部字段；`finalize.py` 输出 `RESULT: PASS`。
- [ ] 没有编造实验细节；没有把 PNG 等二进制放入 Skill 提交包。

## 命令

```bash
python3 /skills/weekly-skill/scripts/resolve_versions.py --input /input --work /app/work
python3 /skills/weekly-skill/scripts/apply_local_edit.py --base /input/<选中的底图> \
  --spec /app/work/edit_spec.json --out /app/output/figure.png \
  --report /app/work/edit_report.json --work /app/work --input /input
python3 /skills/weekly-skill/scripts/make_before_after.py --before /input/<选中的底图> \
  --after /app/output/figure.png --out /app/output/before_after.png
python3 /skills/weekly-skill/scripts/finalize.py --input /input --work /app/work --output /app/output
```
