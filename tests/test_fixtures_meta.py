"""fixture 自检：保证测试语料库本身与规格一致（文件名 = 期望规则、编码、无私有路径）。"""

from __future__ import annotations

import tomllib
from pathlib import Path

from docxmgr import rules_builtin  # noqa: F401
from docxmgr.rules import REGISTRY

FIX = Path(__file__).parent / "fixtures" / "md"
INVALID = FIX / "invalid"
VALID = FIX / "valid"
FORBIDDEN_SUBSTRINGS = ("DigitalTwin", "Materials/", "贝启者", "lscatfish")


def _rule_files() -> list[tuple[Path, str]]:
    out = []
    for p in sorted(INVALID.glob("*.md")):
        if p.name == "README.md":
            continue
        out.append((p, p.stem.replace(".", "/", 1)))
    return out


def test_invalid_fixture_names_map_to_registered_rules():
    names = [rid for _, rid in _rule_files()]
    assert len(names) >= 25
    for rid in names:
        assert rid in REGISTRY, f"{rid} 不是已登记规则"


def test_invalid_fixtures_are_unique_per_rule():
    names = [rid for _, rid in _rule_files()]
    assert len(names) == len(set(names))


def test_fixtures_are_utf8_without_bom_except_bom_fixture():
    for p in FIX.rglob("*.md"):
        raw = p.read_bytes()
        raw.decode("utf-8")
        if p.name != "MD.BOM.md":
            assert not raw.startswith(b"\xef\xbb\xbf"), p


def test_fixtures_contain_no_private_project_references():
    for p in FIX.rglob("*.md"):
        text = p.read_text(encoding="utf-8")
        for s in FORBIDDEN_SUBSTRINGS:
            assert s not in text, f"{p.name} 含私有引用 {s!r}"


ROOT = Path(__file__).parents[1]
# 扫描范围 = 真正对外发布的内容：wheel 里的包（实测 uv build 只打 docxmgr/，docs/examples/tests 都不进）
# + 随仓库发布的合成样例与测试。docs/ 是开发留档，可以提到参考项目（brief.md 更是用户原文、只读）。
_SCAN_DIRS = ("src/docxmgr", "examples", "tests")
_SCAN_SUFFIX = (".py", ".toml", ".md", ".svg", ".yml")
# 这个文件自己：禁止词表就写在这里，扫自己必然命中
_SELF = Path(__file__).resolve()


def test_core_and_examples_contain_no_project_specific_knowledge():
    """H5/H6：核心包、样例、测试里不得有任何具体项目的知识。

    以前这条只扫 fixtures 目录，于是规则描述里一句"命中项目禁用词表（如'课题组'）"在 src/ 里活了很久——
    规则本身标 layer=project、词表来自项目覆盖，但文案把某个团队的用词偏好带进了通用包。
    核心只描述机制，不举任何具体词。
    """
    hits: list[str] = []
    for d in _SCAN_DIRS:
        for p in (ROOT / d).rglob("*"):
            if not p.is_file() or not p.name.endswith(_SCAN_SUFFIX) or p.resolve() == _SELF:
                continue
            text = p.read_text(encoding="utf-8", errors="replace")
            for s in (*FORBIDDEN_SUBSTRINGS, "课题组", "孪生体", "比赛附件"):
                if s in text:
                    hits.append(f"{p.relative_to(ROOT).as_posix()} 含 {s!r}")
    assert not hits, "核心/样例/测试里出现项目知识：\n  " + "\n  ".join(hits)


def test_valid_fixture_exercises_every_spec_construct():
    text = (VALID / "full-syntax.md").read_text(encoding="utf-8")
    must = [
        "{#sec:",
        "{#fig:",
        "{#tab:",
        "{#eq:",
        "[@fig:",
        "[@tab:",
        "[@eq:",
        "[@sec:",
        "[@T1",
        "$$",
        "$x_i",
        "**粗体**",
        "*斜体*",
        "`行内代码`",
        "- 无序",
        "1. 嵌套",
        "|:---:|",
        ": 实测数据",
        "#### ",
        "> 引用",
        "```",
        "<!--",
        "](https://",
        "\\pagebreak",
        "{#eq:stream sub}",
        "[@eq:stream@a]",
        "（a）",
        "（b）",
        ": 两路对比",
    ]
    missing = [m for m in must if m not in text]
    assert not missing, missing


def test_legacy_fixture_uses_only_legacy_spellings():
    text = (FIX / "legacy" / "legacy-chapter.md").read_text(encoding="utf-8")
    for s in ("^ 图", "^^ 表", "![[", "\\tag{", "[T1]", "[S1-2", "<br>", "# 1 "):
        assert s in text, s


def test_document_toml_examples_parse():
    for name in ("document.toml", "assets.toml", "references.toml"):
        for root in ("acceptance-report", "sensor-calibration"):
            p = Path(__file__).parents[1] / "examples" / root / name
            tomllib.loads(p.read_text(encoding="utf-8"))
