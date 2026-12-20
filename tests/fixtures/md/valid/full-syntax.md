# 概述 {#sec:overview}

本章覆盖规格支持的全部语法。系统构成如[@fig:arch]所示，数据见[@tab:data]，公式见[@eq:gain]，另见[@sec:nested]与文献[@T1; @T2]。

![系统构成](../../../../../examples/acceptance-report/assets/sample.svg){#fig:arch width=80mm}

## 嵌套节 {#sec:nested}

### 三级节 {#sec:third}

#### 四级标题（不编号）

普通段落含**粗体**、*斜体*、`行内代码`与行内公式$x_i + \alpha$。

- 无序项一
- 无序项二
  1. 嵌套有序项
  2. 嵌套有序项

| 序号 | 项目 | 数值 |
|:---:|:---|---:|
| 1 | 温度 | 25.0 |
| 2 | 压力 | 101.3 |
: 实测数据 {#tab:data}

$$
K_p = \frac{u}{e}
$$ {#eq:gain}

多行子式：

$$
u = \frac{\partial \psi}{\partial y}, \quad
v = -\frac{\partial \psi}{\partial x}
$$ {#eq:stream sub}

引用子式[@eq:stream@a]，图组[@fig:compare@b]：

（a）输入 ![子图 a](../../../../../examples/acceptance-report/assets/step_response.png)
（b）输出 ![子图 b](../../../../../examples/acceptance-report/assets/step_response.png)
: 两路对比 {#fig:compare}

> 引用块段落，原样保留。

```text
code block line 1
code block line 2
```

<!-- 注释不渲染 -->

[相对链接](overview.md)与[外部链接](https://example.com)。

\pagebreak
