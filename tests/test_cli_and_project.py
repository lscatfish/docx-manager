from __future__ import annotations

from pathlib import Path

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
