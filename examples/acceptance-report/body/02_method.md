# 验收方法 {#sec:method}

本章说明各验收项目的测试条件、步骤与数据处理方法。

## 测试条件 {#sec:conditions}

测试在下列环境条件下进行：环境温度25 ℃，相对湿度45%，供电电压AC 220 V±10%。控制器预热30 min后开始测试。测试前按式[@eq:pass-rate]定义合格率，作为结果判定的统一口径。

$$
\eta = \frac{N_{\mathrm{pass}}}{N_{\mathrm{total}}} \times 100\%
$$ {#eq:pass-rate}

式中，$N_{\mathrm{pass}}$ 为合格项数，$N_{\mathrm{total}}$ 为总项数。

## 步进响应测试 {#sec:step-test}

速度环施加额定转速10%的阶跃给定，记录转速反馈曲线。超调量$\sigma$与调节时间$t_s$按式[@eq:metrics]计算。

$$
\sigma = \frac{n_{\max} - n_{\mathrm{ss}}}{n_{\mathrm{ss}}} \times 100\%, \quad
t_s = t\bigl(|n(t) - n_{\mathrm{ss}}| \le 0.02\,n_{\mathrm{ss}}\bigr)
$$ {#eq:metrics sub}

式中，$n_{\max}$ 为峰值转速，$n_{\mathrm{ss}}$ 为稳态转速。数据处理步骤：

1. 截取阶跃给定前1 s至稳定后2 s的采样段；
2. 对转速反馈做5点滑动平均；
3. 按式[@eq:metrics@a]计算超调量，按式[@eq:metrics@b]读取调节时间。

记录仪的采样设置如下：

```text
sample rate : 10 kHz
channel     : speed feedback (pulse/r), setpoint (r/min)
filter      : moving average, n = 5
```

## 两档转速对比 {#sec:compare}

为比较不同给定下的响应，分别在1,500 r/min与3,000 r/min下测试，结果见[@fig:compare]。

（a）1,500 r/min ![低档给定下的转速响应](../assets/step_response.png)
（b）3,000 r/min ![高档给定下的转速响应](../assets/step_response.png)
: 两档转速下的阶跃响应 {#fig:compare}
