"""性能计时：五段拆分（任务书：不只看总时长），以及 build.json / verify 的接入。"""

from __future__ import annotations

import json
import time
from pathlib import Path

from docxmgr.timing import (
    STAGES,
    add_timings,
    format_stages,
    merge_timings,
    new_timings,
    report,
    timed,
)
from helpers import _run, init_project


def test_timed_accumulates_and_nests():
    t = new_timings()
    with timed(t, "parse"):
        time.sleep(0.01)
    with timed(t, "parse"):
        time.sleep(0.01)
    assert 15 <= t["parse"] < 500  # 累加，不是覆盖
    add_timings(t, "assets", 12.3)
    assert t["assets"] == 12.3


def test_timed_with_none_is_a_noop_and_still_runs_body():
    ran = []
    with timed(None, "parse"):
        ran.append(1)
    assert ran == [1]


def test_timed_lets_exceptions_through():
    """计时不吞业务异常——构建失败该照常失败。"""
    t = new_timings()
    try:
        with timed(t, "render"):
            raise ValueError("boom")
    except ValueError:
        pass
    else:
        raise AssertionError("异常被吞了")
    assert t["render"] >= 0


def test_report_subtracts_nested_assets_from_render():
    """素材嵌在生成里面：report() 把它从"生成"里扣掉，让五段之和 ≈ 总时长。"""
    t = new_timings()
    t.update({"parse": 1.0, "assets": 100.0, "render": 500.0, "write": 2000.0, "verify": 50.0})
    r = report(t)
    assert r["render"] == 400.0  # 500 - 100
    assert r["total"] == 2551.0  # 1 + 100 + 400 + 2000 + 50


def test_report_never_goes_negative():
    t = new_timings()
    t.update({"assets": 10.0, "render": 4.0})  # 计时抖动下可能出现
    assert report(t)["render"] == 0.0


def test_merge_skips_none_and_sums():
    a = new_timings()
    a["verify"] = 5.0
    b = new_timings()
    b["verify"] = 7.0
    b["parse"] = 2.0
    m = merge_timings(a, None, b)
    assert m["verify"] == 12.0 and m["parse"] == 2.0


def test_format_stages_lists_all_five_with_zh_names():
    s = format_stages(new_timings())
    for name in ("解析", "素材", "生成", "写出", "验收"):
        assert name in s, s
    assert s.endswith("ms（共 0）"), s


def test_build_records_all_stages(tmp_path: Path, monkeypatch, capsys):
    """build --pdf 成功后 build.json 的 timings_ms 五段齐全；write 段真有数（不是恒 0）。"""
    import docxmgr.render.document as rd

    root = init_project(tmp_path, title="报告")
    (root / "body" / "01_overview.md").write_text(
        "# 概述 {#sec:a}\n\n## 背景 {#sec:b}\n\n正文一段。\n", encoding="utf-8"
    )

    def fake_render(docx, pdf, *, backend="auto", update_fields=True):
        time.sleep(0.02)
        Path(pdf).write_bytes(b"%PDF-1.4\n%%EOF\n")
        return "word"

    monkeypatch.setattr(rd, "docx_to_pdf", fake_render)
    assert _run(["-C", str(root), "build", "--pdf", "--backend", "word"]) == 0
    rec = json.loads(next((root / "build").glob("*.build.json")).read_text(encoding="utf-8"))
    t = rec["timings_ms"]
    assert set(t) == {*STAGES, "total"}, t
    for stage in ("parse", "render", "write"):
        assert t[stage] > 0, f"{stage} 段不应为 0：{t}"
    assert t["verify"] == 0  # build 不做验收
    assert t["write"] >= 20  # 含 fake_render 的 20 ms
    # --debug 打印五行文字
    assert _run(["--debug", "-C", str(root), "build", "--pdf", "--backend", "word"]) == 0
    out = capsys.readouterr().out
    assert "耗时：解析" in out and "写出" in out, out


def test_verify_json_exposes_timings_and_counts_verify_stage(tmp_path: Path, monkeypatch, capsys):
    import docxmgr.render.document as rd

    root = init_project(tmp_path, title="报告")
    (root / "body" / "01_overview.md").write_text(
        "# 概述 {#sec:a}\n\n## 背景 {#sec:b}\n\n正文一段。\n", encoding="utf-8"
    )
    monkeypatch.setattr(rd, "docx_to_pdf", lambda *a, **k: "word")
    assert _run(["-C", str(root), "build"]) == 0
    capsys.readouterr()
    assert _run(["--format", "json", "-C", str(root), "verify", "--levels", "source,docx"]) == 0
    data = json.loads(capsys.readouterr().out)
    t = data["timings_ms"]
    assert t["verify"] > 0, t  # source + docx 两级检查的耗时
    assert t["parse"] == 0 and t["write"] == 0  # 没带 --build：构建四段为 0
