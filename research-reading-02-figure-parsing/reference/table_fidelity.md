# 原表保真规则（字面表格）

题面要求「逐一解析清单内真实图片，以及 `material.json` 内全部字面表格」。原表是**字面来源**，
任何改写都可能被判定为不忠实。

## 1. 找表

```bash
python3 "$SKILL/scripts/tables.py" --input "$I" --work "$W"
```

输出 `tables.json` 与 `tables.md`：按 `required_literal_source_table_ids` 逐个在 material JSON 里
定位对象/键，规范化为 `columns` + `rows`（若源里有 `rows/data/cells/values/entries/records`）
或 `literal_text` / `flat_text`（无结构化行时）。**找不到的 id 明确标 MISSING，不要补造。**

## 2. 写表

`reading.json` 的 `tables[]` 每条：

```json
{
  "table_id": "C01-P003",
  "caption_or_source": "Table 1 ... (optional; copy title if present)",
  "columns": ["header 1", "header 2"],
  "rows": [["cell", "cell"], ["cell", "cell"]],
  "units": "optional",
  "notes": "optional"
}
```

- `columns` 与 `rows` **逐字**复制输入表：不改大小写、不换单位、不四舍五入、不补行列、
  不重排、不合并单元格。行数/列数须与源表一致（校验会逐格比对）。
- 源表没有结构化行时（`tables.json` 里 `rows` 为空），必须提供 `literal_text`：从
  `tables.md` 的 `literal_blob` 或 `tables.json.flat_text` 中抄一段连续原文（校验做逐字子串）。
- 表头/分组/条件（如温度、批次、误差类型）写在 `notes` 或 claim 的 `location`；源表有
  `caption/title` 就抄进 `caption_or_source`。
- 缺失值保留原样（`—`、`N/A`、空）；**不要**换算或补值。
- 如果源表数字/表头本身有冲突或无法解释的单位：逐字保留，并在 `uncertainties` 记录冲突，
  不擅自改表或交换列。

## 3. 引用表的结论（claims）

- `kind: "direct_read"` 且 `source_id` 是表 id：必须给 `quote`（从该表逐字摘的单元格/片段，
  校验会检查在 `flat_text` 中）和 `reading_method: "table_literal"`，`location` 写清行/列
  （如 `row 1, column 'Tensile strength (MPa)'`）。
- 从表做比较/推断（如「ABS 的伸长率最高」）：可以作为 `direct_read`（若直接比较表内数值，
  写清涉及的行/列 + quote 涉及单元格）或 `inferred`（给 `basis`）。
- 表里没有的值不要写进 claim；需要计算（差值/比值/均值）时写 `reading_method: "computed"`
  并在 `uncertainty`/`basis` 写公式与输入。

## 4. 与原图/正文交叉核对

- 表格与图片/图注的数值不一致 → 在 `uncertainties` 记录，不静默选一个。
- 正文提到但包里没有的原表/原图 → `unprovided_figures` 或 `uncertainties`，不构造。
- 多张表分组/条件不同时，在 `notes` 写清各自条件，避免跨表比较错配。
