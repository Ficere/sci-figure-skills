"""最少示例：只提供 make_figure()，不负责导出。

真实案例由平台提供自己的作图脚本；本文件仅用于本地自检
（合成数据，非任何隐藏/正式案例）。
"""


def make_figure():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    x = np.linspace(0, 10, 120)
    fig, axes = plt.subplots(1, 2, figsize=(6.0, 3.6))
    ax = axes[0]
    ax.plot(x, np.sin(x), color="#1f77b4", linewidth=1.2, label="sample A")
    ax.plot(x, np.cos(x) * 0.8, color="#d62728", linewidth=1.0, label="sample B")
    ax.set_xlabel("Time (min)")
    ax.set_ylabel("Normalised signal (a.u.)")
    ax.set_title("(a) Kinetics")
    ax.legend(frameon=False, fontsize=9)
    ax.grid(alpha=0.25, linewidth=0.4)

    ax2 = axes[1]
    ax2.bar([0, 1, 2, 3], [1.0, 0.85, 1.15, 0.92], color=["#2ca02c", "#ff7f0e", "#9467bd", "#17becf"])
    ax2.set_xticks([0, 1, 2, 3])
    ax2.set_xticklabels(["C1", "C2", "C3", "C4"])
    ax2.set_ylabel("Relative yield")
    ax2.set_title("(b) Conversion")
    fig.suptitle("Synthetic export self-check figure", fontsize=11)
    fig.tight_layout()
    return fig
