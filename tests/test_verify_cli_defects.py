"""`verify` 命令登记在 docs/cli.md §15 的缺陷逐条回归（阶段 7，d3）。

每条对应 §15 旧编号：① 没出 PDF 退出 0 → 1；② --build --pdf 不把 pdf 级加进 --levels；③ --build 没有配置
闸门（覆盖 build/ 里的上一次产物）；④ --require 的级别名事后才校验；⑤ TOC-FIELD 的提示不分后端；
⑥ 规则登记与实现不一致；⑨ 文档级检查只给到部件（见 test_verify_pdf_rules.py）。
这些测试不依赖本机有没有 Word / LibreOffice：渲染函数整个换掉。
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from helpers import _run, init_project
from verify_fixtures import RENAMES, make_renamed_project, sha256, synth_pdf

TNR = "ABCDEF+TimesNewRomanPSMT"  # 基准模板的西文字体（带子集前缀）
BODY_PDF = [[(TNR, "body text", 100)]]  # 一页、一行正文


def _only(root: Path, suffix: str) -> Path:
    found = [p for p in (root / "build").iterdir() if p.name.endswith(suffix)]
    assert len(found) == 1, f"build/ 里 {suffix} 应恰有 1 个，实际 {found}"
    return found[0]


@pytest.fixture
def proj(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    import docxmgr.render.document as rd

    root = init_project(tmp_path, title="报告")
    (root / "body" / "01_overview.md").write_text(
        "# 概述 {#sec:a}\n\n## 背景 {#sec:b}\n\n正文一段。\n", encoding="utf-8", newline="\n"
    )

    def fake_render(docx, pdf, *, backend: str = "auto", update_fields: bool = True) -> str:
        synth_pdf(Path(pdf), BODY_PDF)
        return "word"

    monkeypatch.setattr(rd, "docx_to_pdf", fake_render)
    return root


def _fingerprint(p: Path) -> tuple[str, int]:
    return (sha256(p), p.stat().st_mtime_ns)


# ---------------- ① 没出 PDF：与 build --pdf 同一种失败 ----------------


def test_pdf_requested_but_not_rendered_fails_like_build(proj: Path, monkeypatch, capsys):
    """`verify --build --pdf` 没有 PDF 后端：以前只进未验证项 + 一条 warn，退出 0；`build --pdf` 是 1。
    同一个意图（要了 PDF）在两个命令里必须是同一种失败。"""
    import docxmgr.render.document as rd
    from docxmgr.render.backend import RenderBackendError

    def no_backend(*a, **k):
        raise RenderBackendError(
            "无可用渲染后端。word: 缺少可选依赖 win32com：安装 docx-manager[word]"
        )

    monkeypatch.setattr(rd, "docx_to_pdf", no_backend)
    for args in (["build", "--pdf"], ["verify", "--build", "--pdf"]):
        capsys.readouterr()
        rc = _run(["-C", str(proj), *args])
        out = capsys.readouterr().out
        assert rc == 1, (args, rc, out)
        failed = [ln for ln in out.splitlines() if "BUILD/PDF-FAILED" in ln]
        assert len(failed) == 1 and "[error]" in failed[0], (args, out)
        assert "docx-manager[word]" in failed[0], (args, out)  # 原因要带出来
    assert _only(proj, ".docx").is_file(), "DOCX 仍写出：PDF 失败不连累 DOCX"


# ---------------- ② --build --pdf 把 pdf 级加进 --levels ----------------


def test_build_pdf_adds_pdf_level_without_writing_levels(proj: Path, capsys):
    """帮助文字说"同时导出 PDF 并跑 pdf 级"，以前不写 --levels …pdf 就只出文件不验。"""
    assert _run(["-C", str(proj), "verify", "--build", "--pdf", "--backend", "word"]) == 0
    out = capsys.readouterr().out
    assert "已验证级别：source, docx, pdf（后端 word，1 页）" in out, out
    assert "PDF/PAGE-COUNT" in out and "未验证项" not in out, out


def test_explicit_levels_narrow_the_run_but_pdf_is_still_added(proj: Path, capsys):
    """--levels 只写 docx：source 不跑（按用户写的来），但 --build --pdf 的 pdf 级照样加上——
    "--pdf" 的含义就是"导出并验收"，不会因为写了 --levels 就退回成只出文件。"""
    rc = _run(
        [
            "-C",
            str(proj),
            "verify",
            "--build",
            "--pdf",
            "--backend",
            "word",
            "--levels",
            "docx",
        ]
    )
    out = capsys.readouterr().out
    assert rc == 0 and "已验证级别：docx, pdf（后端 word，1 页）" in out, out
    assert "PDF/PAGE-COUNT" in out and "source 级（未要求）" in out, out

    # 不带 --build：--pdf 没有任何作用（没有构建就没有"本次导出的 PDF"可验）
    assert _run(["-C", str(proj), "verify", "--pdf", "--levels", "docx"]) == 0
    out = capsys.readouterr().out
    assert "已验证级别：docx\n" in out and "pdf 级（未要求）" in out, out


# ---------------- ③ --build 的配置闸门 ----------------


def _break_template_hash(root: Path) -> None:
    manifest = root / "document.toml"
    text = manifest.read_text(encoding="utf-8")
    good = re.search(r'sha256 = "([0-9a-f]{64})"', text).group(1)
    manifest.write_text(text.replace(good, "0" * 64), encoding="utf-8")


def test_verify_build_refuses_to_build_on_config_error(proj: Path, capsys):
    """项目配置有 error：`build` 默认拒绝构建；`verify --build` 以前照样重建并覆盖 build/ 里的 DOCX。
    现在同样不构建——上一次的有效产物原样留着（H9），也不拿它当本次的验收证据。"""
    assert _run(["-C", str(proj), "--quiet", "build"]) == 0
    docx = _only(proj, ".docx")
    before = _fingerprint(docx)
    _break_template_hash(proj)

    rc = _run(["-C", str(proj), "verify", "--build", "--levels", "source,docx"])
    out = capsys.readouterr().out
    assert rc == 1 and "CFG/TEMPLATE-HASH-MISMATCH" in out, (rc, out)
    assert "项目配置有 error，未构建" in out, out
    assert "已验证级别：source\n" in out, out
    assert _fingerprint(docx) == before, "有 error 时覆盖了 build/ 里的上一次产物（H9）"
    assert sorted(p.name for p in (proj / "build").iterdir()) == sorted([docx.name]), (
        "闸门不该在 build/ 里留下任何文件"
    )


def test_config_gate_applies_to_pdf_too_and_keep_going_opt_out(proj: Path, capsys):
    """闸门对 PDF 同样成立（不渲染）；--keep-going 与 build 的同名选项一致：明确要求时照常构建。"""
    _break_template_hash(proj)
    rc = _run(["-C", str(proj), "verify", "--build", "--pdf", "--backend", "word"])
    out = capsys.readouterr().out
    assert rc == 1 and "BUILD/PDF-FAILED" not in out, (rc, out)  # 闸门挡住的不算"渲染失败"
    assert not list((proj / "build").glob("*.pdf")), out
    assert "pdf 级（项目配置有 error，未构建" in out, out

    assert _run(["-C", str(proj), "verify", "--build", "--keep-going", "--levels", "docx"]) == 1
    out = capsys.readouterr().out
    assert "CFG/TEMPLATE-HASH-MISMATCH" in out, out  # 错误照报（所以退出 1）
    assert "已验证级别：docx" in out and _only(proj, ".docx").is_file(), out


# ---------------- ④ --require 的级别名先校验 ----------------


@pytest.mark.parametrize(
    "req", ["nope", "source:wordx", "pdf:word2007", "", ":word", "source:libreoffice:extra"]
)
def test_bad_require_argument_is_rejected_before_any_check_runs(proj: Path, capsys, req):
    """级别名 / 后端名拼错：立刻退出 3，不跑检查、不出报告（与 --levels 拼错一致）。
    以前级别名等全部检查跑完才校验：报告照常输出，最后才说参数错了。"""
    rc = _run(["-C", str(proj), "verify", "--require", req])
    captured = capsys.readouterr()
    assert rc == 3, (req, rc, captured.out, captured.err)
    assert captured.out == "", (req, captured.out)
    assert "--require" in captured.err, (req, captured.err)


def test_bad_levels_and_bad_require_report_the_first_one_only(proj: Path, capsys):
    rc = _run(["-C", str(proj), "verify", "--levels", "nope", "--require", "alsonope"])
    captured = capsys.readouterr()
    assert rc == 3 and captured.out == ""
    assert "未知级别 ['nope']" in captured.err and "alsonope" not in captured.err, captured.err


# ---------------- ⑤ TOC-FIELD 的提示按事实说话 ----------------


def _toc_line(out: str) -> str:
    lines = [ln for ln in out.splitlines() if "DOCX/TOC-FIELD" in ln]
    assert len(lines) == 1, out
    return lines[0]


def test_toc_hint_without_any_pdf(proj: Path, capsys):
    """没有已知后端导出的 PDF：不能说"PDF 已由后端刷新"。"""
    assert _run(["-C", str(proj), "verify", "--build", "--levels", "docx"]) == 0
    line = _toc_line(capsys.readouterr().out)
    assert "[info]" in line and "PDF 目录未验：没有已知后端导出的 PDF" in line, line
    assert "已由后端刷新" not in line, line


def test_toc_hint_follows_the_backend_that_made_the_pdf(proj: Path, monkeypatch, capsys):
    import docxmgr.render.document as rd

    assert _run(["-C", str(proj), "verify", "--build", "--pdf", "--backend", "word"]) == 0
    capsys.readouterr()
    assert _run(["-C", str(proj), "verify", "--levels", "docx,pdf"]) == 0
    line = _toc_line(capsys.readouterr().out)
    assert "PDF 已由后端刷新" in line and "或只交付 PDF" in line, line

    def lo_render(docx, pdf, *, backend: str = "auto", update_fields: bool = True) -> str:
        synth_pdf(Path(pdf), BODY_PDF)
        return "libreoffice"

    monkeypatch.setattr(rd, "docx_to_pdf", lo_render)
    assert _run(["-C", str(proj), "verify", "--build", "--pdf", "--backend", "libreoffice"]) == 0
    out = capsys.readouterr().out
    assert "后端 libreoffice，1 页" in out, out
    line = _toc_line(out)
    assert "PDF 未刷新：LibreOffice 后端不更新目录" in line, line
    assert "已由后端刷新" not in line and "只能当预览" in line, line


def test_toc_hint_after_docx_only_rebuild_says_pdf_is_unverified(proj: Path, capsys):
    """Word 导出过 PDF，之后只重建了 DOCX（版面已变）：旧 PDF 的目录不能再被说成"已刷新"。"""
    assert _run(["-C", str(proj), "verify", "--build", "--pdf", "--backend", "word"]) == 0
    capsys.readouterr()
    (proj / "body" / "01_overview.md").write_text(
        "# 概述 {#sec:a}\n\n改过的正文，版面变了。\n", encoding="utf-8", newline="\n"
    )
    assert _run(["-C", str(proj), "--quiet", "build"]) == 0
    assert _run(["-C", str(proj), "verify", "--levels", "docx"]) == 0
    line = _toc_line(capsys.readouterr().out)
    assert "PDF 目录未验" in line and "已由后端刷新" not in line, line


# ---------------- 报告可信：没验的级别不写后缀、未验证项不说两遍 ----------------


def test_report_lines_when_build_has_render_errors(proj: Path, monkeypatch, capsys):
    """渲染有 error、产物未写出：docx / pdf 级各说一次原因，不验旧产物，不重复"构建产物（…）"。"""
    import docxmgr.render.document as rd
    from docxmgr.diagnostics import Diagnostic, Location, Severity

    real = rd.build_project

    def leaky(project, **kw):
        kw["collector"].add(
            Diagnostic(
                "MD/RAW-HTML", Severity.ERROR, "不支持的块", location=Location(file="x.md", line=1)
            )
        )
        return real(project, **kw)

    monkeypatch.setattr(rd, "build_project", leaky)
    (proj / "build").mkdir(exist_ok=True)
    (proj / "build" / "stale.docx").write_bytes(b"old")
    (proj / "build" / "stale.pdf").write_bytes(b"old")
    rc = _run(
        ["-C", str(proj), "verify", "--build", "--pdf", "--backend", "word", "--levels", "docx,pdf"]
    )
    out = capsys.readouterr().out
    assert rc == 1, out
    assert "已验证级别：（无）" in out, out
    mentions = [ln.strip() for ln in out.splitlines() if "构建产物" in ln]
    assert len(mentions) == 2 and all("未写出" in m for m in mentions), out
    assert mentions[0].startswith("- docx 级（") and mentions[1].startswith("- pdf 级（"), out
    assert (proj / "build" / "stale.docx").read_bytes() == b"old", "H9：旧产物原样留着"


# ---------------- 改了样式名的项目走完整条 CLI ----------------


def test_cli_verify_on_project_with_renamed_styles(tmp_path: Path, capsys):
    """换个模板（样式名全是中文）：逐段规则照常运行——反样（正文段里的软回车）照样报，位置精确到 xpath。
    以前认的是内置模板的 styleId（BodyText…），这个项目上这条检查静默跳过、verify 退出 0。"""
    from docx import Document

    root = make_renamed_project(tmp_path / "renamed")
    assert _run(["-C", str(root), "--quiet", "build"]) == 0, capsys.readouterr().out
    d = Document(str(_only(root, ".docx")))
    target = next(
        p for p in d.paragraphs if p.style.name == RENAMES["Body Text"] and p.text.strip()
    )
    n = [el for el in d.element.body if el.tag.endswith("}p")].index(target._p) + 1
    target.add_run().add_break()
    broken = tmp_path / "broken.docx"
    d.save(str(broken))

    rc = _run(["-C", str(root), "verify", "--levels", "docx", "--docx", str(broken)])
    out = capsys.readouterr().out
    assert rc == 1, out
    hits = [ln for ln in out.splitlines() if "DOCX/SOFT-RETURN" in ln]
    assert len(hits) == 1, out
    assert hits[0].startswith(
        f"docx:word/document.xml#/w:document/w:body/w:p[{n}] [error] DOCX/SOFT-RETURN"
    ), hits[0]
    assert "摘要：1 error" in out, out
