# 科研阅读 02｜科研图表解析（合成示例任务）

仅依据包内材料完成解析：逐一解析 `organizer_supplied_scope.required_actual_image_files` 中的真实图片
以及 `required_literal_source_table_ids` 指向的全部原表；提取可读的轴、单位、图例、数据/趋势、
表头/分组/条件和不确定性。未给像素的图（Figure 2）只在 `unprovided_figures` 列缺口，不构造点/轴/误差线。

本案例为合成示例（PNG 由 `selfcheck.py` 生成，表格数值均为虚构），仅用于演示输入输出契约与自检。
