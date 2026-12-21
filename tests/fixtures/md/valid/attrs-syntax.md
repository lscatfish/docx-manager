# 属性语法 {#sec:attrs}

本章覆盖属性语法的每个位置。行内片段可以嵌套：一段宋体里换几个字[加粗的文字]{bold}，也可以[外层[内层]{italic}继续]{bold}。

片段里的交叉引用仍然是引用：见[@sec:attrs]{bold}；链接与普通引用不受影响：[链接文字](https://example.com)与[@sec:attrs]。

片段与图片只吃紧跟其后的那一组，段末再多出一组才属于段落——这一段自己的属性就是末尾那一组：见[甲]{bold}{keep_next}

段落属性写在段末：这一段保持与下段同页。 {keep_next}

或者紧跟着另起一行（中间不能有空行）：
{align=center}

多行段落把属性写在最后一行的行末。
这是第二行。 {indent=2}

## 标题行末的完整写法 {#sec:attrs-heading numbered=false}

正文引用表格[@tab:attrs]与公式[@eq:attrs]。

| 序号 | 测量值 |
|:---|:---:|
| {colspan=2} 横跨两列的一格 |  |
| {header} 温度 | 25.0 |
: 带单元格属性的表 {#tab:attrs}

![系统构成](../../../../../examples/acceptance-report/assets/sample.svg){#fig:attrs width=80mm align=center}

$$
y = kx + b
$$ {#eq:attrs}

正文里合法的花括号不是属性：空集记作 `{}`，配置片段写成行内代码 `{"a": 1}`，模板占位符 {{title}} 原样保留。
