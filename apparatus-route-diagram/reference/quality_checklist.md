# 交付前自检清单（逐项勾）

对应题面六类要素：**科学实体、空间关系、数据编码、图例标注、可编辑源文件、导出格式**，
以及「来源与修改记录」。

## A. 内容（科学实体 & 连接；正确性 15 / 完整 5 / 可核验 5）

- [ ] `canonical.json` 里的每个节点都能在材料里找到（`source` + `evidence` 可回读且
      `validate_canonical.py` PASS）。
- [ ] 节点数量与材料一致：装置清单里的部件/容器没有漏画（含废液瓶、收集器这类「末端」）。
- [ ] 连线方向 = 原文流向；「入口/出口」没反；分流/合流/回流画到了正确对象。
- [ ] 技术路线的阶段顺序与原文一致；回退/返工边标了 `feedback` 且回到正确阶段；
      没有把回退画成前进箭头。
- [ ] 阈值/数值（流量、温度、时长、通道数、评分）逐字来自材料，没改数字、没换单位。
- [ ] 没有编造材料外的部件/连接/结论；缺失项在 `uncertainties` 并在图上「待确认」。

## B. 图面（空间关系 & 数据编码 & 图例）

- [ ] 分区/阶段顺序清楚，标题在顶、图例在底，版面方向符合任务要求。
- [ ] 每个节点标签完整（换行可接受，不能截断/缺字）；`sublabel` 与接口可读。
- [ ] 没有节点重叠、边穿节点文字、标签压标签、元素溢出画布。
- [ ] 图例覆盖所有用到的节点类型和边类型；每种图例项的线型/颜色/形状与图里一致。
- [ ] `data_encoding` 的通道、映射、单位、范围与图面实际缩放一致；数值有来源。
- [ ] 打开 PNG 实际目视过；不能目视时在 `changes.md` 写明「未做人工目视验证」。

## C. 交付物（可编辑源文件 & 导出格式 & 记录）

- [ ] `diagram.svg`：可解析；含 `layer-zones/edges/nodes/legend/annotations` 与
      `node-<id>`/`edge-<id>` 命名组；`<metadata>` 内有来源清单；用文本编辑器能改标签。
- [ ] `diagram.png`：真 PNG、非空白、方向与 `layout.orientation` 一致、分辨率足够
      （宽≥1500px 或 2×）；文件大小合理。
- [ ] `diagram.pdf`：`%PDF-` 头、至少 1 页、可打开；`changes.md` 写明是矢量还是 300dpi
      光栅；矢量转换器可用时优先矢量。
- [ ] `changes.md`：实体表（含来源+摘录）、连接表、图例、数据编码、版面/导出参数、字体、
      校验结果、不确定性、人工确认与版本齐全。
- [ ] `result.json`：`case_id` + 契约全部字段 + `checks` + `sources` + `files`（sha256）。
- [ ] 契约要求的所有文件名都存在且非空（`finalize.py RESULT: PASS`）。

## D. 异常与诚实

- [ ] 缺字/缺字体、渲染失败、PDF 退化、无法解析的 PDF/DOCX、材料冲突都在
      `changes.md` / `result.json.limitations` 写明，没有静默吞掉。
- [ ] 没有把平台隐藏案例或自检合成样例冒充正式结果；`examples/` 标注为合成示例。
- [ ] 没有在 `result.json` 或报告里编造分数/评测结论。

## 一键复查

```bash
python3 /skills/weekly-skill/scripts/validate_canonical.py \
  --canonical /app/work/canonical.json --input /input --work /app/work
python3 /skills/weekly-skill/scripts/finalize.py \
  --input /input --work /app/work --output /app/output
# 两者都 PASS 才交付；再看 result.json 的 checks / files / limitations
```
