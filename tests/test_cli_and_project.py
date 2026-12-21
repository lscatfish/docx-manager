from __future__ import annotations

import re
import zipfile
from pathlib import Path

import pytest

from docxmgr.cli import main
from docxmgr.diagnostics import Severity
from helpers import ids, init_project, load


def _run(args: list[str]) -> int:
    return main(args)


def test_cli_init_then_profile_and_rules(tmp_path: Path, capsys):
    rc = _run(["init", str(tmp_path / "p"), "--title", "测试"])
    assert rc == 0
    assert _run(["-C", str(tmp_path / "p"), "rules", "explain", "TEXT/QUOTE-STRAIGHT"]) == 0
    out = capsys.readouterr().out
    assert "生效级别：error" in out
    assert _run(["-C", str(tmp_path / "p"), "rules", "explain", "TEXT/TERM-FORBIDDEN"]) == 0
    assert "生效级别：off" in capsys.readouterr().out
    assert _run(["-C", str(tmp_path / "p"), "template", "check"]) == 0


def test_cli_en_profile_turns_off_cjk_rules(tmp_path: Path, capsys):
    _run(["init", str(tmp_path), "--title", "Report", "--language", "en"])
    _run(["-C", str(tmp_path), "rules", "explain", "TEXT/SPACE-ZH-EN"])
    assert "生效级别：off" in capsys.readouterr().out


def test_cli_refuses_overwrite_without_force(tmp_path: Path, capsys):
    init_project(tmp_path)
    rc = _run(["init", str(tmp_path), "--title", "x"])
    assert rc == 2
    assert "--force" in capsys.readouterr().err


def test_cli_no_project_returns_config_error(tmp_path: Path, capsys):
    rc = _run(["-C", str(tmp_path), "rules", "explain", "TEXT/QUOTE-STRAIGHT"])
    assert rc == 3


def test_cli_json_output_for_rules_explain(tmp_path: Path, capsys):
    init_project(tmp_path)
    rc = _run(["-C", str(tmp_path), "--format", "json", "rules", "explain", "TEXT/QUOTE-STRAIGHT"])
    assert rc == 0
    out = capsys.readouterr().out
    assert '"level": "error"' in out and '"origin": "core"' in out


def test_cli_profile_list_has_both_baselines(capsys):
    assert _run(["profile", "list"]) == 0
    out = capsys.readouterr().out
    assert "zh-technical-report" in out and "en-technical-report" in out


def test_cli_rules_list_filters_planned_by_default(capsys):
    assert _run(["rules", "list"]) == 0
    active = capsys.readouterr().out.count("\n")
    assert _run(["rules", "list", "--all"]) == 0
    assert capsys.readouterr().out.count("\n") > active


def test_cli_schema_export(tmp_path: Path):
    out = tmp_path / "schema"
    assert _run(["--quiet", "schema", "export", "-o", str(out)]) == 0
    assert (out / "document.toml.schema.json").is_file()
    assert (out / "template.toml.schema.json").is_file()


def test_cli_template_build_subcommand(tmp_path: Path, capsys):
    init_project(tmp_path)
    rc = _run(
        [
            "template",
            "build",
            str(tmp_path / "templates" / "base.toml"),
            "-o",
            str(tmp_path / "t2.docx"),
        ]
    )
    assert rc == 0
    assert (tmp_path / "t2.docx").is_file()
    assert "sha256=" in capsys.readouterr().out


def test_project_reports_unknown_role_and_rule(tmp_path: Path):
    init_project(tmp_path)
    m = tmp_path / "document.toml"
    m.write_text(
        m.read_text(encoding="utf-8")
        + '\n[[parts]]\nrole = "nonexistent"\n[overrides.rules."NOPE/RULE"]\nlevel = "warn"\n',
        encoding="utf-8",
    )
    c, proj = load(tmp_path)
    assert "CFG/UNKNOWN-ROLE" in ids(c, Severity.ERROR)
    assert "CFG/RULE-UNKNOWN" in ids(c, Severity.ERROR)
    assert proj is not None  # 仍可加载，便于一次看全问题


def test_project_detects_template_hash_mismatch(tmp_path: Path):
    init_project(tmp_path)
    t = tmp_path / "templates" / "base.docx"
    data = bytearray(t.read_bytes())
    data[-1] ^= 0xFF
    t.write_bytes(bytes(data))
    c, _ = load(tmp_path)
    assert "CFG/TEMPLATE-HASH-MISMATCH" in ids(c, Severity.ERROR)


def test_project_detects_part_source_escape_and_missing(tmp_path: Path):
    init_project(tmp_path)
    m = tmp_path / "document.toml"
    m.write_text(
        m.read_text(encoding="utf-8").replace(
            'source = "front/abstract.md"', 'source = "../outside.md"'
        ),
        encoding="utf-8",
    )
    c, _ = load(tmp_path)
    assert "CFG/PATH-ESCAPES-ROOT" in ids(c, Severity.ERROR)


def test_project_rule_level_lock_is_reported(tmp_path: Path):
    init_project(tmp_path)
    m = tmp_path / "document.toml"
    m.write_text(
        m.read_text(encoding="utf-8") + '\n[overrides.rules."STRUCT/DUP-ID"]\nlevel = "off"\n',
        encoding="utf-8",
    )
    c, _ = load(tmp_path)
    assert "CFG/RULE-LEVEL-LOCKED" in ids(c, Severity.ERROR)


# ---------- 子代理实测发现的 CLI 缺陷（回归）----------


def test_profile_show_works_inside_project_without_name(tmp_path: Path, capsys):
    """② profile show 的项目模式曾因 needs_project=False 失效。"""
    init_project(tmp_path)
    rc = _run(["-C", str(tmp_path), "profile", "show", "--section", "profile"])
    assert rc == 0
    assert "zh-technical-report" in capsys.readouterr().out


def test_profile_show_outside_project_without_name_is_config_error(tmp_path: Path, capsys):
    rc = _run(["-C", str(tmp_path), "profile", "show"])
    assert rc == 3
    assert "--name" in capsys.readouterr().err


def test_template_check_accepts_partial_arguments(tmp_path: Path):
    """③ 只给 --docx 或只给 --profile 都应能用项目上下文补齐另一个。"""
    init_project(tmp_path)
    docx = tmp_path / "templates" / "base.docx"
    assert _run(["-C", str(tmp_path), "template", "check", "--docx", str(docx)]) == 0
    assert _run(["-C", str(tmp_path), "template", "check", "--profile", "zh-technical-report"]) == 0


def test_template_check_outside_project_without_both_is_usage(tmp_path: Path):
    assert _run(["-C", str(tmp_path), "template", "check"]) == 2


def test_rules_explain_surfaces_config_errors_and_exits_3(tmp_path: Path, capsys):
    """④ 项目有 CFG 错误时 rules explain 曾退出 0 且不显示错误。"""
    init_project(tmp_path)
    m = tmp_path / "document.toml"
    m.write_text(
        m.read_text(encoding="utf-8") + '\n[overrides.rules."STRUCT/DUP-ID"]\nlevel = "off"\n',
        encoding="utf-8",
    )
    rc = _run(["-C", str(tmp_path), "rules", "explain", "TEXT/QUOTE-STRAIGHT"])
    out = capsys.readouterr().out
    assert rc == 3
    assert "生效级别：error" in out and "CFG/RULE-LEVEL-LOCKED" in out


def test_init_force_overwrites_only_owned_files(tmp_path: Path):
    """⑤ init --force 曾覆盖骨架里所有同名文件（含用户改过的正文）。"""
    init_project(tmp_path, title="报告")
    chapter = tmp_path / "body" / "01_overview.md"
    chapter.write_text("# 我改过的章节 {#sec:mine}\n", encoding="utf-8")
    (tmp_path / "README.md").write_text("my readme", encoding="utf-8")
    (tmp_path / "document.toml").write_text("schema_version = 1\n", encoding="utf-8")
    assert _run(["init", str(tmp_path), "--title", "报告", "--force"]) == 0
    assert chapter.read_text(encoding="utf-8") == "# 我改过的章节 {#sec:mine}\n"
    assert (tmp_path / "README.md").read_text(encoding="utf-8") == "my readme"
    assert "zh-technical-report" in (tmp_path / "document.toml").read_text(encoding="utf-8")


def test_init_cjk_title_gets_dated_id_and_latin_unchanged(tmp_path: Path):
    """⑥ 纯中文标题曾得到无意义的 id "report"。"""
    init_project(tmp_path / "a", title="设备验收报告")
    assert (tmp_path / "a" / "document.toml").read_text(encoding="utf-8").count(
        'id = "report-'
    ) == 1
    init_project(tmp_path / "b", title="Sensor Report", language="en")
    assert 'id = "sensor-report"' in (tmp_path / "b" / "document.toml").read_text(encoding="utf-8")


@pytest.mark.parametrize("language", ["zh", "en"])
def test_init_leaves_no_unresolved_placeholder(tmp_path: Path, language: str):
    """骨架里不带 .tmpl 后缀的示例文字（front/abstract.md）曾带 `{{title}}`，而 init 只替换 .tmpl 文件：
    占位符原样写进项目，再原样进了 DOCX（work-log 2026-12-21 13:15）。
    现在示例文字里不再放占位符（标题里若有"中英文之间的空格"，替换进示例句会让刚 init 的项目
    lint 就报 TEXT/SPACE-ZH-EN）。"""
    title = "Markdown 宽度" if language == "zh" else "Sensor Report"
    assert _run(["init", str(tmp_path), "--title", title, "--language", language]) == 0
    # 模板规格里的页眉 / 页脚占位符是有意保留的：{{page}} 由 template build 换成页码域，
    # {{part}} / {{chapter}} 由渲染时按节替换（template/build.py、render/document.py）。
    # 除此之外，生成的任何文本文件都不该再带 {{…}}。
    by_design = {"templates/base.toml": {"{{page}}", "{{part}}"}}
    leftovers: dict[str, list[str]] = {}
    scanned: list[str] = []
    for p in sorted(tmp_path.rglob("*")):
        if not p.is_file() or p.suffix == ".docx":  # base.docx 是二进制产物，下面另行检查
            continue
        rel = p.relative_to(tmp_path).as_posix()
        scanned.append(rel)
        found = set(re.findall(r"\{\{[^{}]*\}\}", p.read_text(encoding="utf-8")))
        if found - by_design.get(rel, set()):
            leftovers[rel] = sorted(found)
    # 扫描面里确实有出过问题的文件——否则下面的断言失败不了
    assert "front/abstract.md" in scanned and "document.toml" in scanned
    assert leftovers == {}
    # 症状那一端也卡住：构建出来的正文里不能有占位符；标题本身要进得了正文（封面 / 标题）
    assert _run(["-C", str(tmp_path), "build"]) == 0
    with zipfile.ZipFile(next((tmp_path / "build").glob("*.docx"))) as z:
        body = z.read("word/document.xml").decode("utf-8")
    assert "{{" not in body
    assert title in body


# ---------- 子代理第二轮实测发现的缺陷（回归）----------


def test_template_show_missing_file_is_environment_not_internal(tmp_path: Path, capsys):
    """① 缺失/非 docx 文件曾以 5（内部错误）退出；应为 4。"""
    assert _run(["template", "show", str(tmp_path / "nope.docx")]) == 4
    assert "不存在" in capsys.readouterr().err
    bad = tmp_path / "bad.docx"
    bad.write_text("not a docx", encoding="utf-8")
    assert _run(["template", "show", str(bad)]) == 4


def test_template_check_bad_profile_name_reports_not_found(tmp_path: Path, capsys):
    """② check --profile <错名> 曾只报"缺参数"退出 2，吞掉 PROFILE-NOT-FOUND。"""
    init_project(tmp_path)
    rc = _run(["-C", str(tmp_path), "template", "check", "--profile", "no-such-profile"])
    assert rc == 1
    assert "CFG/PROFILE-NOT-FOUND" in capsys.readouterr().out


def test_quiet_suppresses_template_build_line(tmp_path: Path, capsys):
    """③ --quiet 曾压不掉 template build 的"已生成"行。"""
    init_project(tmp_path)
    rc = _run(
        [
            "--quiet",
            "template",
            "build",
            str(tmp_path / "templates" / "base.toml"),
            "-o",
            str(tmp_path / "t.docx"),
        ]
    )
    assert rc == 0
    assert capsys.readouterr().out == ""


def test_rules_explain_origin_has_file_and_line(tmp_path: Path, capsys):
    """⑤ ADR 006 要求 origin 精确到 file:line；en profile 关闭了 CJK 规则。"""
    init_project(tmp_path, title="Report", language="en")
    assert _run(["-C", str(tmp_path), "rules", "explain", "TEXT/QUOTE-STRAIGHT"]) == 0
    out = capsys.readouterr().out
    assert "profile:<builtin:en-technical-report.toml>:" in out


# ---------- build 命令（阶段 2）----------


def test_build_writes_docx_and_exits_zero(tmp_path: Path, capsys):
    init_project(tmp_path, title="报告")
    out = tmp_path / "b" / "x.docx"
    assert _run(["--quiet", "-C", str(tmp_path), "build", "-o", str(out)]) == 0
    assert out.is_file()


def test_build_strict_does_not_crash(tmp_path: Path):
    """子代理实测：--strict 曾 AttributeError（Collector 无 has_warn）退出 5。"""
    init_project(tmp_path, title="报告")
    out = tmp_path / "x.docx"
    assert _run(["--quiet", "-C", str(tmp_path), "build", "--strict", "-o", str(out)]) == 0


def test_build_strict_fails_on_warn(tmp_path: Path, monkeypatch):
    init_project(tmp_path, title="报告")
    out = tmp_path / "x.docx"
    assert _run(["--quiet", "-C", str(tmp_path), "build", "-o", str(out)]) == 0
    # 注入一个 warn 级诊断（资产规则在阶段 3/4 才接入 build；这里只验证 --strict 语义）
    import docxmgr.render.blocks as rb
    from docxmgr.diagnostics import Diagnostic, Severity

    orig = rb._render_one

    def _warned(ctx, b, container):
        if type(b).__name__ == "Heading" and not ctx.collector.has_warn:
            ctx.collector.add(Diagnostic("DOCX/FORMAT-DRIFT", Severity.WARN, "模拟 warn"))
        return orig(ctx, b, container)

    monkeypatch.setattr(rb, "_render_one", _warned)
    assert _run(["--quiet", "-C", str(tmp_path), "build", "--strict", "-o", str(out)]) == 1


def test_build_with_config_error_returns_3_without_writing(tmp_path: Path):
    init_project(tmp_path, title="报告")
    (tmp_path / "document.toml").write_text("schema_version = 1\n[project]\n", encoding="utf-8")
    out = tmp_path / "x.docx"
    assert _run(["--quiet", "-C", str(tmp_path), "build", "-o", str(out)]) == 3
    assert not out.exists(), "配置有 error 时不写半成品"


def test_build_pdf_without_backend_returns_1(tmp_path: Path, monkeypatch):
    """要求了 --pdf 却没出 PDF：按 ADR 006 退出 1，不能退出 0。"""
    import docxmgr.render.document as rd

    init_project(tmp_path, title="报告")

    def _fail(*_a, **_k):
        from docxmgr.render.backend import RenderBackendError

        raise RenderBackendError("模拟：无渲染后端")

    monkeypatch.setattr(rd, "docx_to_pdf", _fail)
    out = tmp_path / "x.docx"
    assert _run(["--quiet", "-C", str(tmp_path), "build", "--pdf", "-o", str(out)]) == 1
    assert out.is_file(), "DOCX 仍应写出；只是 PDF 未交付"


def test_build_json_output_has_output_and_pages(tmp_path: Path, capsys):
    import json

    init_project(tmp_path, title="报告")
    out = tmp_path / "x.docx"
    assert _run(["--format", "json", "-C", str(tmp_path), "build", "-o", str(out)]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["output"].endswith(".docx") and data["pdf"] is None


# ---------- lint --fix（H8：先给 diff，只做确定性修订）----------


def test_lint_fix_dry_run_shows_diff_and_does_not_write(tmp_path: Path, capsys):
    init_project(tmp_path, title="报告")
    f = tmp_path / "body" / "01_overview.md"
    f.write_text(
        '# 概述 {#sec:a}\n\n# 3 手写编号 {#sec:b}\n\n他说"直引号"。中文,半角.\n\n行尾空格  \n',
        encoding="utf-8",
    )
    before = f.read_text(encoding="utf-8")
    rc = _run(["-C", str(tmp_path), "lint", "--fix", "--dry-run"])
    out = capsys.readouterr().out
    assert rc == 0
    assert "-# 3 手写编号" in out and "+# 手写编号" in out
    assert "“直引号”" in out
    assert f.read_text(encoding="utf-8") == before, "dry-run 不得改文件"


def test_lint_fix_applies_only_deterministic_fixes(tmp_path: Path):
    init_project(tmp_path, title="报告")
    f = tmp_path / "body" / "01_overview.md"
    f.write_text(
        '# 概述 {#sec:a}\n\n# 3 手写编号 {#sec:b}\n\n他说"直引号"。中文,半角.\n\n行尾空格  \n\n```\n# 9 代码里不改\n他说"也不改"\n```\n\n$\\tag{1}$ 公式不动。\n\n[链接](https://x.y/a,b) 不动。\n',
        encoding="utf-8",
    )
    assert _run(["-C", str(tmp_path), "lint", "--fix"]) == 0
    after = f.read_text(encoding="utf-8")
    assert "# 手写编号 {#sec:b}" in after
    assert "“直引号”。中文，半角。" in after
    assert "行尾空格\n" in after
    assert '# 9 代码里不改\n他说"也不改"' in after, "代码块内不改"
    assert "$\\tag{1}$" in after, "公式不动"
    assert "[链接](https://x.y/a,b) 不动" in after, "链接目标不动"


def test_lint_reports_then_clean_after_fix(tmp_path: Path, capsys):
    init_project(tmp_path, title="报告")
    f = tmp_path / "body" / "01_overview.md"
    f.write_text("# 概述 {#sec:a}\n\n# 3 手写 {#sec:b}\n", encoding="utf-8")
    assert _run(["-C", str(tmp_path), "lint"]) == 1
    assert "MD/HEADING-NUMBER-HANDWRITTEN" in capsys.readouterr().out
    assert _run(["-C", str(tmp_path), "lint", "--fix"]) == 0
    assert _run(["-C", str(tmp_path), "lint"]) == 0


def test_lint_strict_fails_on_warn(tmp_path: Path):
    init_project(tmp_path, title="报告")
    f = tmp_path / "body" / "01_overview.md"
    f.write_text("# 概述 {#sec:a}\n\n正文  有连续空格。\n", encoding="utf-8")
    assert _run(["-C", str(tmp_path), "lint"]) == 0
    assert _run(["-C", str(tmp_path), "lint", "--strict"]) == 1


def test_lint_part_filter(tmp_path: Path, capsys):
    init_project(tmp_path, title="报告")
    assert _run(["-C", str(tmp_path), "lint", "--part", "ch-overview"]) == 0
    assert _run(["-C", str(tmp_path), "lint", "--part", "nope"]) == 3


def test_lint_fix_leaves_single_line_comment_and_inline_math(tmp_path: Path):
    """子代理实测：单行 <!-- --> 注释与行内 $…$ 曾被 --fix 改动。"""
    init_project(tmp_path, title="报告")
    f = tmp_path / "body" / "01_overview.md"
    f.write_text(
        '# 概述 {#sec:a}\n\n<!-- 提示："不改" -->\n\n行内 $\\tag{1}$ 不动。\n', encoding="utf-8"
    )
    before = f.read_text(encoding="utf-8")
    assert _run(["-C", str(tmp_path), "lint", "--fix"]) == 0
    assert f.read_text(encoding="utf-8") == before


def test_lint_fix_json_output_is_pure_json(tmp_path: Path, capsys):
    import json

    init_project(tmp_path, title="报告")
    (tmp_path / "body" / "01_overview.md").write_text(
        "# 概述 {#sec:a}\n\n# 3 手写 {#sec:b}\n", encoding="utf-8"
    )
    assert _run(["--format", "json", "-C", str(tmp_path), "lint", "--fix", "--dry-run"]) == 0
    json.loads(capsys.readouterr().out)  # 不得混入 diff 文本


def test_lint_part_does_not_false_report_cross_part_xref(tmp_path: Path):
    """子代理实测：--part 只给编号器选中部件，跨部件引用曾假报 UNRESOLVED。"""
    init_project(tmp_path, title="报告")
    # 在附录部件里放一个 ID，正文引用它；只 lint 正文部件
    (tmp_path / "appendix" / "a_checklist.md").write_text("# 附录 {#app:x}\n", encoding="utf-8")
    (tmp_path / "body" / "01_overview.md").write_text(
        "# 概述 {#sec:a}\n\n见[@app:x]。\n", encoding="utf-8"
    )
    assert _run(["-C", str(tmp_path), "lint", "--part", "ch-overview"]) == 0


def test_lint_fix_strips_tag_in_display_math_only(tmp_path: Path):
    """子代理实测：\tag 曾一处都删不掉（$$ 行在 FIXES 之前就被跳过，FIXES 里那条是死代码）。"""
    init_project(tmp_path, title="报告")
    f = tmp_path / "body" / "01_overview.md"
    f.write_text(
        "# 概述 {#sec:a}\n\n$$ y = ax^2 \\tag{1} $$ {#eq:a}\n\n$$\ny = x \\tag{2}\n$$ {#eq:b}\n\n行内 $a \\tag{3} b$。\n\n```\n$$ \\tag{9} $$\n```\n",
        encoding="utf-8",
    )
    assert _run(["-C", str(tmp_path), "lint"]) == 1, "应报 MATH/TAG-NOT-ALLOWED"
    assert _run(["-C", str(tmp_path), "lint", "--fix"]) == 0
    after = f.read_text(encoding="utf-8")
    assert "\\tag{1}" not in after and "\\tag{2}" not in after
    assert "\\tag{3}" in after, "行内公式不动"
    assert "\\tag{9}" in after, "代码块不动"
    assert "{#eq:a}" in after and "{#eq:b}" in after, "ID 属性保留"
    assert _run(["-C", str(tmp_path), "lint"]) == 0, "修完应干净"


def test_every_fixable_rule_has_a_fix_implementation():
    """H8 一致性：规则标 fixable，--fix 就必须真会修；否则 rules list 对用户撒谎。"""
    import importlib.resources
    import tomllib

    from docxmgr import rules_builtin
    from docxmgr.commands.lint import FIXES, _profile_fixes
    from docxmgr.rules import REGISTRY

    implemented = {f[0] for f in FIXES} | {"MD/BOM", "MD/TAB"}  # 后两条在 _fix_text 里特判
    # 随 profile 变化的修订：对两套内置 profile 都算上（SPACE-UNIT 依赖 [text] 的单位分组）
    for name in ("zh-technical-report", "en-technical-report"):
        data = tomllib.loads(
            importlib.resources.files("docxmgr.data.profiles")
            .joinpath(f"{name}.toml")
            .read_text(encoding="utf-8")
        )
        implemented |= {f[0] for f in _profile_fixes(data)}
    fixable = {r for r in REGISTRY if REGISTRY[r].fixable and rules_builtin.STATUS[r] == "active"}
    assert fixable <= implemented, f"标 fixable 但 --fix 未实现：{sorted(fixable - implemented)}"


def test_lint_fix_bom_tab_and_zh_en_space(tmp_path: Path):
    init_project(tmp_path, title="报告")
    f = tmp_path / "body" / "01_overview.md"
    f.write_bytes("\ufeff# 概述 {#sec:a}\n\n使用 PID\t控制器。\n".encode("utf-8"))
    assert _run(["-C", str(tmp_path), "lint", "--fix"]) == 0
    raw = f.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf"), "BOM 应删除"
    assert b"\t" not in raw, "Tab 应替换"
    assert "使用PID控制器。" in raw.decode("utf-8"), "中英文间空格应删除"


def test_lint_config_error_exits_3_like_build(tmp_path: Path):
    """配置错（CFG/*）与内容错分开：配置错退出 3（与 build 一致），内容错退出 1。"""
    init_project(tmp_path, title="报告")
    (tmp_path / "assets.toml").write_text(
        "schema_version = 1\n[assets]\nbad = 1\n", encoding="utf-8"
    )
    rc = _run(["-C", str(tmp_path), "lint"])
    assert rc in (
        1,
        3,
    )  # assets.toml 的 CFG 错是否进 lint 取决于是否加载；下面用 document.toml 保证
    (tmp_path / "document.toml").write_text("schema_version = 1\n[project]\n", encoding="utf-8")
    assert _run(["-C", str(tmp_path), "lint"]) == 3
    assert _run(["-C", str(tmp_path), "lint", "--fix", "--dry-run"]) == 3, (
        "配置错时 --fix 不得写文件也不得退出 0"
    )


def test_lint_fix_returns_1_when_unfixable_errors_remain(tmp_path: Path):
    """--fix 后仍有不可自动修的 error → 1（曾恒退出 0）。"""
    init_project(tmp_path, title="报告")
    (tmp_path / "body" / "01_overview.md").write_text(
        "# 概述 {#sec:a}\n\n![图](missing.png){#fig:x}\n\n引用不存在的 [@fig:nope]。\n",
        encoding="utf-8",
    )
    assert _run(["-C", str(tmp_path), "lint", "--fix"]) == 1


def test_malformed_assets_and_references_exit_3_not_5(tmp_path: Path):
    """[[assets]] 写成 [assets]、[[references]] 缺 key/type：曾是 AttributeError/KeyError → 退出 5。"""
    init_project(tmp_path, title="报告")
    (tmp_path / "assets.toml").write_text(
        "schema_version = 1\n[assets]\nbad = 1\n", encoding="utf-8"
    )
    assert _run(["-C", str(tmp_path), "lint"]) == 3
    (tmp_path / "assets.toml").write_text(
        'schema_version = 1\n[[assets]]\nid = "a"\npath = "x.png"\n', encoding="utf-8"
    )
    (tmp_path / "references.toml").write_text(
        "schema_version = 1\n[[references]]\nbad = 1\n", encoding="utf-8"
    )
    assert _run(["-C", str(tmp_path), "lint"]) == 3


def test_lint_fix_never_rewrites_attribute_blocks(tmp_path: Path):
    """子代理实测：--fix 曾把 {#fig:id width=600px} 改成 "600 px"，解析器读成无单位的 600 → 默认 mm，
    图撑到两页宽；而 lint 根本没报它（违反 H8"只修报告过的"）。"""
    init_project(tmp_path, title="报告")
    f = tmp_path / "body" / "01_overview.md"
    f.write_text(
        "# 概述 {#sec:a}\n\n![图](../assets/sample.svg){#fig:a width=600px}\n\n![二](../assets/sample.svg){#fig:b width=100mm}\n",
        encoding="utf-8",
    )
    before = f.read_text(encoding="utf-8")
    assert _run(["-C", str(tmp_path), "lint", "--fix"]) == 0
    after = f.read_text(encoding="utf-8")
    assert "width=600px" in after and "width=100mm" in after, "属性块被 --fix 改写"
    assert "600 px" not in after
    assert before == after, "无诊断时 --fix 不应改任何东西"


def test_lint_space_unit_follows_profile_for_celsius(tmp_path: Path):
    """zh profile：数字与 ℃ / °C 之间**留**一个空格（阶段 0 规则 11）；% ° 前不留。--fix 方向必须一致。"""
    init_project(tmp_path, title="报告")
    f = tmp_path / "body" / "01_overview.md"
    f.write_text(
        "# 概述 {#sec:a}\n\n温度25°C不对，25 ℃对；湿度45 %不对，45%对。\n", encoding="utf-8"
    )
    assert _run(["-C", str(tmp_path), "lint", "--fix"]) == 0
    after = f.read_text(encoding="utf-8")
    assert "25 °C不对" in after and "25 ℃对" in after, after
    # 修完之后两种写法都合规：不留空格的 % 全部保持无空格，原来写错的 "45 %" 已被改成 "45%"
    assert "45 %" not in after and after.count("45%") == 2, after
    assert "25°C" not in after, after
    assert _run(["-C", str(tmp_path), "lint"]) == 0


def test_rules_explain_project_override_has_file_and_line(tmp_path: Path, capsys):
    """ADR 006：三层来源都要精确到 file:line。项目层曾只到文件（profile 层有行号，漏了这层）。"""
    init_project(tmp_path, title="报告")
    m = tmp_path / "document.toml"
    s = m.read_text(encoding="utf-8")
    assert "[overrides]" in s
    m.write_text(
        s.replace(
            "[overrides]\n",
            '[overrides]\n[overrides.rules."TEXT/PLACEHOLDER-TEXT"]\nlevel = "warn"\n',
            1,
        ),
        encoding="utf-8",
    )
    line = next(
        i
        for i, ln in enumerate(m.read_text(encoding="utf-8").splitlines(), 1)
        if ln.strip() == 'level = "warn"'
    )
    assert _run(["-C", str(tmp_path), "rules", "explain", "TEXT/PLACEHOLDER-TEXT"]) == 0
    out = capsys.readouterr().out
    assert "生效级别：warn" in out, out  # 项目覆盖压过 profile 的 off
    assert f"project:{m}:{line}" in out, out
    assert "核心默认：error" in out, out  # 仍能看到最底层的默认
