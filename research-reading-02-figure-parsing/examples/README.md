# 示例（合成，非正式案例答案）

`synthetic_case/` 是自造的合成包：一张由 `scripts/selfcheck.py` 运行时生成的 PNG 折线图
（应力-应变，320×240，刻度像素已固定）+ `material.json`（两张虚构力学表 + 一段图注文字）
+ `case.template.json`（含 `organizer_supplied_scope`，`__SHA__` 由自检替换为生成 PNG 的哈希）。
所有数值均为虚构，**不是**任何正式案例的答案。

`example_output/` 是自检在该合成输入上真实跑出的产物：

- `reading_report.md`、`figures.json`、`tables.json`、`claims.json`、`evidence.json`、
  `run_notes.md`、`result.json`
- `reading.input.example.json`：示例 `reading.json`（Agent 写、校验器接受的中间文件）

复现（会在 `--work` 下重新生成 PNG；不会把 PNG 放进 outputs）：

```bash
cd <skill-root>
PYTHONDONTWRITEBYTECODE=1 python3 scripts/selfcheck.py --work /tmp/rfr_selfcheck
```

输出末尾应为 `RESULT: PASS (N/N checks)`。
