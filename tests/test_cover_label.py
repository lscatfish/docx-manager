"""封面字段带标签（比赛封面是"作品名称：…"这种固定字段）；值可以是列表（队员两行）。

profile [cover].fields 里的 label 键 schema 早就有，渲染层一直没读——真实比赛封面需要它。
用项目内私有 profile（extends 内置 + 只覆盖 [cover]）验证，和真实项目的用法一致。
"""

from __future__ import annotations

import re
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from helpers import _run, init_project

PROFILE = """schema_version = 1

[profile]
id = "cover-label-test"
version = "0.1.0"
title = "封面标签测试"
language = "zh-CN"
extends = "zh-technical-report"

[cover]
title_key = "title"

[[cover.fields]]
key = "work"
style = "cover.field"
label = "作品名称"

[[cover.fields]]
key = "author"
style = "cover.field"
label = "参赛队员"
"""

MD = "# 概述 {#sec:a}\n\n正文。\n"


def _paras(docx: Path) -> list[str]:
    z = zipfile.ZipFile(docx)
    doc = z.read("word/document.xml").decode("utf-8")
    return [
        t
        for t in (
            "".join(re.findall(r"<w:t(?: [^>]*)?>([^<]*)</w:t>", p)).strip()
            for p in re.findall(r"<w:p\b[^>]*>(.*?)</w:p>", doc, re.S)
        )
        if t
    ]


def test_cover_fields_with_label_and_list_value(tmp_path: Path):
    root = init_project(tmp_path, title="封面标签")
    (root / "profile.toml").write_text(PROFILE, encoding="utf-8", newline="\n")
    m = (root / "document.toml").read_text(encoding="utf-8")
    m, n = re.subn(r"\[profile\]\n[^\[]*", '[profile]\npath = "profile.toml"\n\n', m, count=1)
    assert n == 1, m[:400]
    m = m.replace('author = ""', 'author = ["甲", "乙"]').replace('client = ""', 'work = "一体机"')
    (root / "document.toml").write_text(m, encoding="utf-8", newline="\n")
    assert _run(["-C", str(root), "build"]) == 0
    ps = _paras(next((root / "build").glob("*.docx")))
    assert "作品名称：一体机" in ps, ps[:8]
    assert "参赛队员：甲" in ps, ps[:8]
    assert "参赛队员：乙" not in ps  # 列表的后续行不重复标签
    assert ps[ps.index("参赛队员：甲") + 1].strip() == "乙", ps[:8]
