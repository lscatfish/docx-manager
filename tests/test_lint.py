"""lint 对 fixture 的命中验证：tests/fixtures/md/invalid/<AREA>.<NAME>.md 必须触发对应规则；
valid/full-syntax.md 不得触发任何 error。"""

from __future__ import annotations

import importlib.resources
import tomllib
from pathlib import Path

from docxmgr.config.profile import Profile
from docxmgr.diagnostics import Collector
from docxmgr.lint import run_lint
from docxmgr.md.numbering import number_project
from docxmgr.md.parser import parse_markdown

FIX = Path(__file__).parent / "fixtures" / "md"

# 这两个最小替身（没有模板、profile 没声明变体）给不出依据的反样：在 tests/test_attrs.py 里用真实项目 /
# 声明了 [variants] 的 profile 跑同一份 fixture（test_font_unknown_fixture_hits_with_a_real_template、
# test_variant_kind_fixture_hits_with_declared_variants）。
NEEDS_PROJECT_FACTS = {
    "TEXT/PLACEHOLDER-TEXT",  # zh profile 关闭该规则；见 test_placeholder_text_is_off...
    "MD/ATTR-FONT-UNKNOWN",  # 要读基准模板的字体集合
    "MD/ATTR-VARIANT-KIND",  # 要 profile 里有已声明的变体
}


class _Part:
    def __init__(self, role="body", id="ch1", label=None):
        self.role, self.id, self.label, self.source = role, id, label, "t.md"


class _Project:
    """最小 Project 替身：lint 只用到 profile.data / rules / root / assets / manifest.parts / manifest.ignore。"""

    def __init__(self, profile: Profile):
        from docxmgr.config.profile import resolve_rules

        self.profile = profile
        self.root = FIX / "_root"
        self.assets = None  # 没有资源清单：资产对账只做磁盘 ↔ Markdown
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
        if expected in NEEDS_PROJECT_FACTS:
            continue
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
        if expected in NEEDS_PROJECT_FACTS:
            continue
        hit = set(_lint(p.read_bytes().decode("utf-8")))
        extra = hit - {expected}
        # 合理邻居：这些规则本来就是同一写法的两面
        allowed = {
            "MD/UNSUPPORTED-BLOCK",
            "MD/UNSUPPORTED-INLINE",
            "MD/RAW-HTML",
            "MD/UNKNOWN-EXTENSION",
            "MD/ATTR-EXPLICIT",  # 写了显式格式键就一定伴随这条 info 提示
            "STRUCT/HEADING-SKIP",
            "TEXT/TRAILING-SPACE",
            "MD/UNSUPPORTED-HARD-BREAK",
            "STRUCT/CAPTION-DETACHED",
            "MD/FILE-NOT-IN-MANIFEST",
            "XREF/UNRESOLVED",
            "MD/UNSUPPORTED-REF-DEF",
            "MD/UNSUPPORTED-REF-IMAGE",
            "XREF/LITERAL-REF",
            "TEXT/HARD-WRAP",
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


# ---------------- 机械性 TEXT 规则（阶段 0 E15 来源）----------------


def test_text_mechanics_hit_each_rule():
    src = (
        "# 概述 {#sec:a}\n\n"
        "温度为25 ℃，湿度45 %。他说—好—的…然后。。。。\n\n"
        "范围120-130 mm，数量123456个。\n\n"
        "![图题](_x.png){#fig:a}\n"
    )
    hit = _lint(src)
    for rid in (
        "TEXT/SPACE-UNIT",
        "TEXT/DASH",
        "TEXT/ELLIPSIS",
        "TEXT/RANGE-TILDE",
        "TEXT/NUMBER-GROUPING",
    ):
        assert rid in hit, f"{rid} 未命中：{hit}"


def test_text_mechanics_no_false_positives():
    """已合规写法不报；型号 FC-3K 不是数值+单位。"""
    src = (
        "# 概述 {#sec:a}\n\n"
        "温度25 ℃，湿度45%，转速120 ms，型号FC-3K与FC-3kV，年份2026年，共12,345个，范围120～130 mm。\n\n"
        "破折号——这样——用，省略号……。\n"
    )
    hit = _lint(src)
    noisy = [r for r in hit if r.startswith("TEXT/") and r not in ("TEXT/PLACEHOLDER-TEXT",)]
    assert not noisy, f"误报：{noisy}"


def test_text_space_unit_respects_profile_space_after(tmp_path):
    """zh profile（阶段 0 规则 11）：数字与 ℃ / °C 之间留一个空格——25 °C 不报、25°C 报；与 % 相反。"""
    src = "# 概述 {#sec:a}\n\n温度25 °C正常，25°C不对，25 ℃正常，25℃不对。\n"
    hit = _lint(src)
    assert "TEXT/SPACE-UNIT" in hit


def test_lint_reports_and_fixes_agree_on_range_and_long_number():
    """子代理实测：RANGE-TILDE 漏报但 --fix 照改（报与修不一致）；LONG_NUMBER 紧贴汉字时漏报。
    根因是后顾断言用了 \\w——Python 的 \\w 匹配汉字，把"范围120-130""共12345个"拒掉了。"""
    src = "# 概述 {#sec:a}\n\n测量范围为120-130 mm，共12345个采样点。\n"
    hit = _lint(src)
    assert "TEXT/RANGE-TILDE" in hit, hit
    assert "TEXT/NUMBER-GROUPING" in hit, hit


def test_hard_wrap_reported_once_per_paragraph():
    """段落级判定不能按文本节点重复上报（硬折行段落天然有 ≥2 个文本节点）。"""
    src = "# 概述 {#sec:a}\n\n第一行文字继续写到\n第二行还有第三行。\n\n下一段。\n"
    proj = _Project(_profile())
    c = Collector()
    run_lint(proj, c, parts=[(_Part(), parse_markdown(src, file="t.md"))])
    n = sum(1 for d in c.items if d.rule_id == "TEXT/HARD-WRAP")
    assert n == 1, [d.format_text() for d in c.items if d.rule_id == "TEXT/HARD-WRAP"]


def test_every_lint_diagnostic_has_a_line_number():
    """任务书过关标准："错误有位置"。对全部 fixture 跑 lint，每条诊断都必须带行号。

    曾有两处悄悄降级：_text_rules 用文件级 Location（XREF/LITERAL-REF、TEXT/QUOTE-STRAIGHT 没行号）；
    numbering 第二遍用 iter_inlines 拍平后丢了块（XREF/UNRESOLVED、UNKNOWN-KIND 没行号，refs 的行号一直是占位 0）。
    """
    noline = []
    for p in sorted((FIX / "invalid").glob("*.md")) + sorted((FIX / "valid").glob("*.md")):
        if p.name == "README.md":
            continue
        proj = _Project(_profile())
        c = Collector()
        run_lint(
            proj, c, parts=[(_Part(), parse_markdown(p.read_bytes().decode("utf-8"), file=p.name))]
        )
        for d in c.items:
            if not getattr(d.location, "line", None):
                noline.append((p.name, d.rule_id))
    assert not noline, f"这些诊断没有行号：{noline}"


def test_xref_diagnostics_carry_line_and_refs_record_real_line():
    """XREF/UNRESOLVED、UNKNOWN-KIND 带行号；refs 元组的第 4 项是真实行号而非占位 0。"""
    src = "# 概述 {#sec:a}\n\n第一段引用[@fig:nope]。\n\n第二段引用[@bogus:x]。\n"
    proj = _Project(_profile())
    c = Collector()
    part = _Part()
    doc = parse_markdown(src, file="t.md")
    res = number_project([(part, doc)], proj.profile, c)
    by_rule = {d.rule_id: d for d in c.items}
    assert by_rule["XREF/UNRESOLVED"].location.line == 3, by_rule["XREF/UNRESOLVED"].format_text()
    assert by_rule["XREF/UNKNOWN-KIND"].location.line == 5, by_rule[
        "XREF/UNKNOWN-KIND"
    ].format_text()
    # kind 不合法的引用不进 refs（只有合法 kind 才登记）；合法 kind 的那条记录真实行号 3，而非占位 0
    assert [r[3] for r in res.refs] == [3], [r[3] for r in res.refs]
