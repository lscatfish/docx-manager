# 设备概述 {#sec:overview}

本章概述验收对象、范围与依据，是新建项目的示例章节，可整体替换。

## 验收对象 {#sec:object}

验收对象为整机及其关键部件。系统构成如[@fig:arch]所示。

![系统构成示意](../assets/sample.svg){#fig:arch width=100mm}

## 验收范围 {#sec:scope}

验收范围见[@tab:scope]，评定依据为验收大纲。

| 序号 | 验收项目 | 范围 | 依据 |
|:---:|:---|:---|:---|
| 1 | 外观检查 | 整机 | 验收大纲 |
| 2 | 功能测试 | 关键部件 | 验收大纲 |
| 3 | 性能测试 | 整机 | 验收大纲 |
: 验收范围 {#tab:scope}

合格率按式[@eq:pass-rate]计算。

$$
\eta = \frac{N_{\mathrm{pass}}}{N_{\mathrm{total}}} \times 100\%
$$ {#eq:pass-rate}

式中，$N_{\mathrm{pass}}$ 为合格项数，$N_{\mathrm{total}}$ 为总项数。

<!-- 注释：写作提示可放在这里，不会进入产物 -->
