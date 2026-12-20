# Overview {#sec:overview}

This chapter outlines the unit under test, the scope and the basis of acceptance. It is sample content for a new project.

## Unit under test {#sec:unit}

The unit under test is the complete machine and its key components. The system is shown in [@fig:arch].

![System block diagram](../assets/sample.svg){#fig:arch width=100mm}

## Acceptance scope {#sec:scope}

The scope is listed in [@tab:scope]; the acceptance plan is the basis for judgement.

| No. | Item | Scope | Basis |
|:---:|:---|:---|:---|
| 1 | Visual inspection | Machine | Acceptance plan |
| 2 | Functional test | Key components | Acceptance plan |
| 3 | Performance test | Machine | Acceptance plan |
: Acceptance scope {#tab:scope}

The pass rate is given by [@eq:pass-rate].

$$
\eta = \frac{N_{\mathrm{pass}}}{N_{\mathrm{total}}} \times 100\%
$$ {#eq:pass-rate}

where $N_{\mathrm{pass}}$ is the number of passed items and $N_{\mathrm{total}}$ the total number of items.

<!-- comment: writing notes go here; never rendered -->
