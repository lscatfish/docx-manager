"""图组并排布局 + 布局表格标记。

图组用无边框表格做并排（每行 per_row 张），表格打 w:tblCaption="docxmgr:figure-group" 标记：
verify 据此不当成内容表格（不查三线表 / 表头），图题紧随其后也算相邻。
以前每行一张图上下排；注释写着"阶段 2 后期用表格实现"一直没做。
"""

from __future__ import annotations

import re
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from helpers import _run, init_project


def _body(docx: Path) -> str:
    return zipfile.ZipFile(docx).read("word/document.xml").decode("utf-8")


def test_figure_group_is_a_marked_layout_table_side_by_side(tmp_path: Path):
    root = init_project(tmp_path, title="图组并排")
    # 在第一张图后面再放一张，紧跟总题 → 图组（规格：多张图 + ": 总题 {#fig:id}"）
    md = next(iter(sorted((root / "body").glob("*.md"))))
    t = md.read_text(encoding="utf-8")
    m = re.search(r"^!\[[^\]]*\]\(([^)]+)\)(\{[^}]*\})\s*$", t, re.M)
    assert m, t[:300]
    group = f"{m.group(0).split('{')[0].rstrip()}\n![（b）子图乙]({m.group(1)})\n: 总图题 {{#fig:grp}}\n"
    md.write_text(t[: m.start()] + group + t[m.end() :], encoding="utf-8", newline="\n")
    md.write_text(
        md.read_text(encoding="utf-8").replace("[@fig:arch]", "[@fig:grp]"),
        encoding="utf-8",
        newline="\n",
    )
    assert _run(["-C", str(root), "build"]) == 0
    docx = next((root / "build").glob("*.docx"))
    body = _body(docx)
    assert 'w:tblCaption w:val="docxmgr:figure-group"' in body, "图组表格没打标记"
    tbl = re.search(r"<w:tbl>(?:(?!</w:tbl>).)*docxmgr:figure-group.*?</w:tbl>", body, re.S)
    assert tbl, "没找到图组表格"
    rows = re.findall(r"<w:tr[ >].*?</w:tr>", tbl.group(0), re.S)
    assert len(rows) == 1, len(rows)  # 两张图并排 = 一行
    cells = re.findall(r"<w:tc>", rows[0])
    assert len(cells) == 2, len(cells)
    assert body.count("<w:drawing") >= 2
    # verify docx 级不把布局表格当内容表格报错
    import contextlib
    import io
    import json

    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = _run(["--format", "json", "-C", str(root), "verify", "--levels", "docx"])
    d = json.loads(buf.getvalue())
    bad = [
        x
        for x in d["diagnostics"]
        if x["rule_id"] in ("DOCX/TABLE-BORDER", "DOCX/CAPTION-ADJACENCY")
    ]
    assert not bad, [(x["rule_id"], x["message"]) for x in bad]
    assert rc == 0, d["summary"]
