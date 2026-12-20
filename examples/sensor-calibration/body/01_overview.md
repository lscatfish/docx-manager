# Overview {#sec:overview}

This report documents the calibration of the tri-axis force sensor mounted on the assembly cell. It covers the measurement setup, the calibration procedure and the residuals achieved. All content is sample text for a new project.

The sensor and its signal chain are shown in [@fig:arch].

![Sensor signal chain](../assets/sample.svg){#fig:arch width=100mm}

## Measurement setup {#sec:setup}

The sensor was loaded with a dead-weight machine in 5 increments per axis. Raw readings were logged at 1 kHz through the charge amplifier listed in [@tab:setup].

| Item | Model | Range | Calibration due |
|:---|:---|:---|:---|
| Force sensor | FC-3K | 3 kN | 2027-03 |
| Charge amplifier | CA-200 | ±10 V | 2027-01 |
| Dead weights | OIML F2 | 0.5–50 kg | 2027-06 |
: Measurement setup {#tab:setup}

## Calibration procedure {#sec:procedure}

For each axis the sensitivity $S$ is obtained by linear regression of output voltage against applied force, see [@eq:sensitivity].

$$
S = \frac{\sum_{i=1}^{n} (F_i - \bar{F})(U_i - \bar{U})}{\sum_{i=1}^{n} (F_i - \bar{F})^2}
$$ {#eq:sensitivity}

where $F_i$ is the applied force and $U_i$ the corresponding output voltage. Cross-talk between axes is measured by loading one axis and recording the other two.

<!-- comment: this example intentionally has no cover, abstract or bibliography to show roles are optional -->
