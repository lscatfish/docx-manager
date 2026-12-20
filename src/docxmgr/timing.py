"""性能计时：把一次构建/验收拆成几段分别计时（任务书：不只看总时长）。

段名固定为五个：parse（解析 + 编号）、assets（图片读取与 SVG 转换）、render（生成 DOCX）、
write（写出文件 + PDF 渲染）、verify（三级验收）。单位毫秒，保留一位小数。

用法：
    timings = new_timings()
    with timed(timings, "parse"):
        ...
    add_timings(timings, "assets", 12.3)      # 累加（素材处理散落在各部件渲染里）

设计约束：
- 计时本身绝不能让构建失败——任何异常都吞掉，只是少一个数字。
- 段与段之间有嵌套（素材发生在"生成"里面），所以各段之和**大于**总时长是正常的；
  报告里"生成"会扣掉其中的素材时间，让五段之和 ≈ 总时长。
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager

STAGES = ("parse", "assets", "render", "write", "verify")

Timings = dict[str, float]


def new_timings() -> Timings:
    return dict.fromkeys(STAGES, 0.0)


def add_timings(t: Timings | None, stage: str, ms: float) -> None:
    """把 ms 累加进某段。t 为 None 时静默忽略（调用方没开计时）。"""
    if t is None:
        return
    t[stage] = t.get(stage, 0.0) + float(ms)


@contextmanager
def timed(t: Timings | None, stage: str) -> Iterator[None]:
    """with 体内（含异常路径）的耗时累加进某段。异常照常向外抛，计时本身不吞业务异常。"""
    if t is None:
        yield
        return
    t0 = time.perf_counter()
    try:
        yield
    finally:
        add_timings(t, stage, (time.perf_counter() - t0) * 1000.0)


def merge_timings(*parts: Timings | None) -> Timings:
    """把几份计时（如 build 的与 verify 的）按段相加。None 跳过。"""
    out = new_timings()
    for p in parts:
        if p:
            for k, v in p.items():
                add_timings(out, k, v)
    return out


def report(t: Timings | None) -> dict[str, float]:
    """给人看的五段：各段四舍五入到 0.1 ms；"render" 扣掉嵌在其中的素材时间；
    另给 total（五段相加，不含嵌套重复）。"""
    out = {k: round(float(t.get(k, 0.0)), 1) for k in STAGES} if t else dict.fromkeys(STAGES, 0.0)
    out["render"] = round(max(out["render"] - out["assets"], 0.0), 1)
    out["total"] = round(sum(out[k] for k in STAGES), 1)
    return out


def format_stages(t: Timings | None) -> str:
    """一行文字，如 "解析 3.1 · 素材 12.4 · 生成 85.0 · 写出 410.2 · 验收 96.5 ms（共 607.2）"。
    小于 0.05 ms 的段显示 0，不刷一堆 0.0x。"""
    r = report(t)
    names = {"parse": "解析", "assets": "素材", "render": "生成", "write": "写出", "verify": "验收"}
    body = " · ".join(f"{names[k]} {r[k]:g}" for k in STAGES)
    return f"{body} ms（共 {r['total']:g}）"
