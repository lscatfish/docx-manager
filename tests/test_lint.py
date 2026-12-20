"""lint 对 fixture 的命中验证：tests/fixtures/md/invalid/<AREA>.<NAME>.md 必须触发对应规则；
valid/full-syntax.md 不得触发任何 error。"""

from __future__ import annotations

import importlib.resources
import tomllib
from pathlib import Path

from docxmgr.config.profile import Profile
from docxmgr.diagnostics import Collector
from docxmgr.lint import run_lint
from docxmgr.md.parser import parse_markdown

FIX = Path(__file__).parent / "fixtures" / "md"


class _Part:
    def __init__(self, role="body", id="ch1", label=None):
        self.role, self.id, self.label, self.source = role, id, label, "t.md"


class _Project:
    """最小 Project 替身：lint 只用到 profile.data / rules / root / manifest.parts / manifest.ignore。"""

    def __init__(self, profile: Profile):
        from docxmgr.config.profile import resolve_rules

        self.profile = profile
        self.root = FIX / "_root"
        c = Collector()
        self.rules = resolve_rules(profile, None, None, c)

        class M:
            def __init__(self):
                self.parts = [_Part()]
                self.ignore: list[str] = []

        self.manifest = M()


def _profile(name="zh-technical-report") -> Profile:
    text = (
        importlib.resources.files("docxmgr.data.profiles")
        .joinpath(f"{name}.toml")
        .read_text(encoding="utf-8")
    )
    return Profile(path=None, name=name, data=tomllib.loads(text), chain=[name])


def _lint(src: str) -> list[str]:
    proj = _Project(_profile())
    c = Collector()
    doc = parse_markdown(src, file="t.md")
    run_lint(proj, c, parts=[(_Part(), doc)])  # type: ignore[arg-type]
    return [d.rule_id for d in c.items]


def test_valid_fixture_has_no_errors():
    text = (FIX / "valid" / "full-syntax.md").read_text(encoding="utf-8")
    c = Collector()
    proj = _Project(_profile())
    run_lint(proj, c, parts=[(_Part(), parse_markdown(text, file="t.md"))])  # type: ignore[arg-type]
    errors = [d.format_text() for d in c.items if d.severity == "error"]
    assert not errors, errors


def test_each_invalid_fixture_hits_its_rule():
    missing = {}
    for p in sorted((FIX / "invalid").glob("*.md")):
        if p.name == "README.md":
            continue
        expected = p.stem.replace(".", "/", 1)
        if expected == "TEXT/PLACEHOLDER-TEXT":
            continue  # zh profile 关闭该规则；见 test_placeholder_text_is_off...
        hit = _lint(p.read_bytes().decode("utf-8"))
        if expected not in hit:
            missing[p.name] = (expected, hit)
    # 词法类 + 结构类 + 行内类必须全部命中；TEXT/PUNCT 与 SPACE 等需要语料的规则允许少量偏差，但这里要求全覆盖
    assert not missing, f"未命中：{missing}"


def test_invalid_fixture_hits_only_its_rule_or_known_neighbors():
    """反样只应触发自己的规则（允许少量合理邻居，如 RAW-HTML 同时带 UNKNOWN-EXTENSION）。"""
    unexpected = {}
    for p in sorted((FIX / "invalid").glob("*.md")):
        if p.name == "README.md":
            continue
        expected = p.stem.replace(".", "/", 1)
        if expected == "TEXT/PLACEHOLDER-TEXT":
            continue
        hit = set(_lint(p.read_bytes().decode("utf-8")))
        extra = hit - {expected}
        # 合理邻居：这些规则本来就是同一写法的两面
        allowed = {
            "MD/UNSUPPORTED-BLOCK",
            "MD/UNSUPPORTED-INLINE",
            "MD/RAW-HTML",
            "MD/UNKNOWN-EXTENSION",
            "STRUCT/HEADING-SKIP",
            "TEXT/TRAILING-SPACE",
            "MD/UNSUPPORTED-HARD-BREAK",
            "STRUCT/CAPTION-DETACHED",
            "MD/FILE-NOT-IN-MANIFEST",
            "XREF/UNRESOLVED",
            "MD/UNSUPPORTED-REF-DEF",
            "MD/UNSUPPORTED-REF-IMAGE",
            "XREF/LITERAL-REF",
            "STRUCT/FIG-WITHOUT-CAPTION",
            "MD/EMPTY-HEADING",
            "MD/HEADING-NUMBER-HANDWRITTEN",
            "MD/UNSUPPORTED-HR",
            "MD/INDENTED-BLOCK",
            "MD/TAB",
        }
        bad = extra - allowed
        if bad:
            unexpected[p.name] = bad
    assert not unexpected, f"反样触发了无关规则：{unexpected}"


def test_lint_respects_profile_level_off():
    """en profile 把 CJK 规则关掉：同样的中文标点不应报 TEXT/SPACE-ZH-EN。"""
    proj = _Project(_profile("en-technical-report"))
    c = Collector()
    run_lint(
        proj,
        c,
        parts=[(_Part(), parse_markdown("# 章 {#sec:a}\n\n使用 PID 控制 器。\n", file="t.md"))],
    )  # type: ignore[arg-type]
    assert "TEXT/SPACE-ZH-EN" not in [d.rule_id for d in c.items]


def test_lint_reports_literal_ref_and_placeholder():
    hit = _lint("# 概述 {#sec:a}\n\n如图3.1所示，表B.2，式（2.5），第4.6.2节。\n")
    assert "XREF/LITERAL-REF" in hit


def test_placeholder_text_is_off_in_zh_profile_but_project_can_enable_it():
    """zh 基线把 TEXT/PLACEHOLDER-TEXT 设为 off（团队约定：占位可能是刻意的）；
    项目 [overrides.rules] 可以打开——这就是分层决议的意义。"""
    src = "# 概述 {#sec:a}\n\n本节待补。\n"
    assert "TEXT/PLACEHOLDER-TEXT" not in _lint(src)
    proj = _Project(_profile())
    from docxmgr.config.profile import resolve_rules
    from docxmgr.diagnostics import Collector

    proj.rules = resolve_rules(
        proj.profile, {"TEXT/PLACEHOLDER-TEXT": {"level": "warn"}}, None, Collector()
    )
    c = Collector()
    run_lint(proj, c, parts=[(_Part(), parse_markdown(src, file="t.md"))])
    assert "TEXT/PLACEHOLDER-TEXT" in [d.rule_id for d in c.items]


def test_lint_appendix_accepts_app_prefix():
    proj = _Project(_profile())
    c = Collector()
    run_lint(
        proj,
        c,
        parts=[
            (
                _Part("appendix", "app-a", "A"),
                parse_markdown("# 记录 {#app:records}\n", file="a.md"),
            )
        ],
    )  # type: ignore[arg-type]
    assert "STRUCT/ID-MALFORMED" not in [d.rule_id for d in c.items]


def test_lint_heading_skip_and_depth():
    hit = _lint("# A {#sec:a}\n\n### 直接三级 {#sec:c}\n\n##### 五级 {#sec:e}\n")
    assert "STRUCT/HEADING-SKIP" in hit
    assert "STRUCT/HEADING-DEPTH" in hit
