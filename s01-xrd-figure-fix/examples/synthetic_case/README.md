# 合成示例包（非隐藏/正式案例）

- `figure.svg` / `data.json` / `tools/svg2png.py` 由 `scripts/selfcheck.py` 生成，用于本地验证。
- 其中 `figure.svg` 注入了四类错误（峰位数值/hkl、PDF 卡号、样品名/图例顺序、图例颜色），
  修复后应得到 `issues.json` 中 11 项修复（`selfcheck.py` 的 case 1）。
- `figure.png` 属于二进制，不放入提交包；运行时由 `tools/svg2png.py` 从修复后的 SVG 生成。
- `tools/svg2png.py` 只是本地自检用的薄封装（调用本 Skill 的近似 Pillow 光栅器）；
  正式图稿包会提供自己的转换工具。
