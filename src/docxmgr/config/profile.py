"""规范包 profile：结构定义、加载（内置/文件/extends 继承）、与项目的分层决议。"""

from __future__ import annotations

import copy
import importlib.resources
from dataclasses import dataclass, field
from pathlib import Path

from ..diagnostics import Collector, Diagnostic, Location
from ..md.attrs import VARIANT_KINDS, VARIANT_NAME_RE
from ..rules import Level, LevelLocked, get, parse_level, resolve_level
from .common import ROLE_DEF
from .schema import (
    SLUG,
    Bool,
    DictOf,
    Enum,
    FileSchema,
    Int,
    Issue,
    ListOf,
    Str,
    Table,
    find_line,
)
from .toml_io import issue_diagnostics, load_toml, read_text

OVERRIDE_RULE = Table(
    {"level": Enum(("error", "warn", "info", "off")), "params": Table({}, closed=False)}
)
TERM_GROUPS = ListOf(Table({"preferred": Str(required=True), "aliases": ListOf(Str())}))

# 命名变体（ADR 009）：稿子里的 ``.名字`` 指到模板里的一个样式。
# kind 决定它能用在哪：paragraph = 段落 / 标题；character = 行内片段。
VARIANT = Table(
    {
        "kind": Enum(VARIANT_KINDS, required=True),
        "style": Str(required=True),  # 模板里的样式名
        "description": Str(),
    }
)

NUMBERED = Table(
    {
        "label": Str(required=True),  # 完整显示标签，如 "图{ch}.{n}"
        "num": Str(required=True),  # 纯编号，如 "{ch}.{n}"
        "appendix_label": Str(),  # 附录内标签；缺省把 {ch} 换成 {label}
        "appendix_num": Str(),
        "caption_position": Enum(("above", "below")),
        "scope": Enum(("chapter", "part", "continuous"), default="chapter"),
    }
)

PROFILE_SCHEMA = FileSchema(
    "profile",
    (1,),
    {
        "profile": Table(
            {
                "id": Str(SLUG, required=True),
                "version": Str(required=True),
                "title": Str(required=True),
                "description": Str(),
                "language": Str(default="zh-CN"),
                "extends": Str(),  # 继承内置 profile（浅表深合并）
            }
        ),
        "roles": DictOf(ROLE_DEF, key_pattern=SLUG),
        "heading": Table(
            {
                "max_depth": Int(1, 6, default=4),
                "numbered_depth": Int(0, 6, default=3),
                "separator": Str(default=" ", nonempty=False),
                "chapter_separator": Str(default="  ", nonempty=False),
            }
        ),
        "list": Table({"max_depth": Int(1, 6, default=3)}),
        "numbering": Table(
            {
                "section": Table(
                    {
                        "chapter": Str(default="{n}"),
                        "section": Str(default="{ch}.{n}"),
                        "subsection": Str(default="{ch}.{n}.{m}"),
                        "subsubsection": Str(default="{ch}.{n}.{m}.{k}"),
                        "appendix": Str(default="{label}"),
                        "appendix_section": Str(default="{label}.{n}"),
                        "appendix_subsection": Str(default="{label}.{n}.{m}"),
                    }
                ),
                "figures": NUMBERED,
                "tables": NUMBERED,
                "equations": Table(
                    {
                        "label": Str(default="（{ch}.{n}）"),
                        "num": Str(default="{ch}.{n}"),
                        "sub_label": Str(default="（{ch}.{n}{sub}）"),
                        "appendix_label": Str(default="（{label}.{n}）"),
                        "appendix_num": Str(default="{label}.{n}"),
                        "placement": Enum(("right", "center"), default="right"),
                    }
                ),
            }
        ),
        "xref": DictOf(
            Table({"pattern": Str(required=True), "field": Bool(default=True)}), key_pattern=None
        ),
        "styles": DictOf(Str(), key_pattern=None),  # 语义样式键 → 模板样式名
        "variants": DictOf(
            VARIANT, key_pattern=VARIANT_NAME_RE
        ),  # 命名变体：.名字 → kind + 模板样式
        "layout": Table(
            {
                "figure_max_width_mm": Int(10, 300, default=150),
                "figure_max_height_mm": Int(10, 300, default=190),
                "content_width_mm": Int(50, 300),
                "table": Table(
                    {
                        "border_top_eighth_pt": Int(1, 12, default=12),  # 单位 1/8 磅：12 = 1.5 pt
                        "border_header_eighth_pt": Int(1, 12, default=6),  # 6 = 0.75 pt
                        "border_bottom_eighth_pt": Int(1, 12, default=12),
                        "total_row_keyword": Str(),
                        "total_row_top_eighth_pt": Int(0, 12, default=6),
                        "inner_horizontal_eighth_pt": Int(0, 12, default=0),
                        "inner_vertical_eighth_pt": Int(0, 12, default=0),
                        "cell_inset_pt": Int(0, 12, default=3),
                        "repeat_header": Bool(default=True),
                        "cant_split": Bool(default=True),
                        "space_before_pt": Int(0, 40, default=0),
                        "space_after_pt": Int(0, 40, default=6),
                        "long_text_chars": Int(1, 100, default=18),
                    }
                ),
                "caption": Table(
                    {
                        "between_caption_types_pt": Int(0, 40, default=20),
                        "figure_to_caption_pt": Int(0, 40, default=0),
                        "after_caption_pt": Int(0, 40, default=0),
                    }
                ),
                "figure_group": Table(
                    {
                        "per_row": Int(1, 6, default=2),
                        "stack_ratio": Int(50, 500, default=140),  # 宽高比 ×100，超过则堆叠
                        "gap_mm": Int(0, 30, default=4),
                        "sublabel_pattern": Str(default="（{sub}）"),
                    }
                ),
                "math": Table(
                    {"size_pt": Int(6, 36, default=12), "font": Str(default="Cambria Math")}
                ),
            }
        ),
        "math": Table(
            {
                "backend": Enum(("auto", "office-xsl", "pandoc"), default="auto"),
                "xsl_path": Str(),
                "macros": DictOf(Str()),  # 项目宏："\operatorname{wrap}" = "\mathrm{wrap}"
            }
        ),
        "citations": Table(
            {
                "style": Str(required=True),
                "superscript": Bool(default=True),
                "collapse_range": Bool(default=True),
                "min_count": Int(0, default=0),
            }
        ),
        "assets": Table(
            {
                "svg": Table(
                    {
                        "policy": Enum(("native", "png", "auto"), default="auto"),
                        "raster_min_dpi": Int(72, 2400, default=300),
                        "require_fallback": Bool(default=True),
                    }
                ),
                # 栅格图（PNG / JPEG）在显示宽度下的最低有效 dpi：ASSET/LOW-RESOLUTION 的阈值。
                # 与上面 svg.raster_min_dpi（SVG 转 PNG 后备的最低分辨率）是两件事。
                "raster": Table({"min_dpi": Int(24, 2400, default=150)}),
                "formats": ListOf(Str(), default=["png", "jpg", "jpeg", "svg"]),
            }
        ),
        "rules": DictOf(OVERRIDE_RULE),
        "terms": Table({"forbidden": Table({}, closed=False), "groups": TERM_GROUPS}),
        "abbreviations": Table({"known": ListOf(Str()), "window_chars": Int(1, 10000, default=60)}),
        "text": Table({}, closed=False),  # TEXT 规则参数（单位表、分组位数等）
        "meta_rules": DictOf(
            Table({}, closed=False)
        ),  # 角色元数据约束（如 abstract_words = [300, 500]）
        "cover": Table(
            {
                "title_key": Str(default="title"),
                "fields": ListOf(
                    Table(
                        {
                            "key": Str(required=True),
                            "style": Str(required=True),
                            "label": Str(),  # 渲染成"标签：值"；列表值的后续行用等宽空格对齐
                            "label_sep": Str(default="："),
                        }
                    )
                ),
            }
        ),
    },
    doc="docx-manager 规范包（profile）：角色、编号、样式映射、版式、引用文字、文献样式、图像策略、规则级别与术语。全部声明式。",
)


@dataclass
class Profile:
    path: Path | None  # None 表示内置
    name: str
    data: dict = field(default_factory=dict)
    chain: list[str] = field(default_factory=list)  # 继承链（内层在外）
    raw: str = ""  # 原始 TOML 文本，供规则来源定位到行（ADR 006：origin 精确到 file:line）
    parent: Profile | None = None  # extends 的父 profile；继承来的规则报到父的位置

    @property
    def id(self) -> str:
        return self.data["profile"]["id"]

    @property
    def version(self) -> str:
        return self.data["profile"]["version"]

    def section(self, key: str, default=None):
        return self.data.get(key, default)

    def roles(self) -> dict:
        return self.data.get("roles", {})

    def style(self, semantic: str) -> str | None:
        return self.data.get("styles", {}).get(semantic)


BUILTIN_DIR = "docxmgr.data.profiles"


def builtin_profile_names() -> list[str]:
    root = importlib.resources.files(BUILTIN_DIR)
    return sorted(p.name[: -len(".toml")] for p in root.iterdir() if p.name.endswith(".toml"))


def _deep_merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in override.items():
        if k in ("extends",):
            continue
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def load_profile(
    *,
    name: str | None,
    path: Path | None,
    collector: Collector,
    base_dir: Path,
    expected_version: str | None = None,
) -> Profile | None:
    """加载内置或文件 profile，处理 extends 继承，做结构校验。"""
    if name is not None:
        res = importlib.resources.files(BUILTIN_DIR) / f"{name}.toml"
        if not res.is_file():
            collector.add(
                Diagnostic(
                    "CFG/PROFILE-NOT-FOUND",
                    get("CFG/PROFILE-NOT-FOUND").default,
                    f"内置 profile {name!r} 不存在",
                    expected="、".join(builtin_profile_names()),
                    suggestion="docxmgr profile list 查看全部；或用 path 指向自定义 profile 文件",
                )
            )
            return None
        text = res.read_text(encoding="utf-8")
        import tomllib

        data = tomllib.loads(text)
        p = Profile(path=None, name=name, data=data, raw=text)
        _validate(p, text, f"<builtin:{name}.toml>", collector)
    else:
        if path is None:
            # 清单已报 CFG/SCHEMA（name/path 二选一）；这里不能 assert 崩成内部错误
            collector.add(
                Diagnostic(
                    "CFG/PROFILE-NOT-FOUND",
                    get("CFG/PROFILE-NOT-FOUND").default,
                    "清单 [profile] 既没有 name 也没有 path",
                    expected="[profile].name（内置）或 [profile].path（文件）二选一",
                )
            )
            return None
        path = path.resolve()
        data = load_toml(path, collector, what="profile ")
        if data is None:
            return None
        raw = read_text(path)
        p = Profile(path=path, name=path.stem, data=data, raw=raw)
        _validate(p, raw, str(path), collector)

    extends = p.data.get("profile", {}).get("extends")
    if extends:
        parent = load_profile(name=extends, path=None, collector=collector, base_dir=base_dir)
        if parent is not None:
            p.parent = parent
            p.data = _deep_merge(parent.data, p.data)
            p.chain = [*parent.chain, extends]
    if expected_version and p.data.get("profile", {}).get("version") != expected_version:
        collector.add(
            Diagnostic(
                "CFG/PROFILE-VERSION",
                get("CFG/PROFILE-VERSION").default,
                f"清单锁定 profile 版本 {expected_version}，实际 {p.data.get('profile', {}).get('version')}",
                expected=expected_version,
                location=Location(file=str(p.path) if p.path else None),
            )
        )
    return p


def _validate(p: Profile, text: str, label: str, collector: Collector) -> None:
    issues = PROFILE_SCHEMA.validate(p.data)
    if issues:
        collector.extend(issue_diagnostics(issues, text=text, file=label))
    PROFILE_SCHEMA.apply_defaults(p.data)


@dataclass(frozen=True)
class EffectiveRule:
    rule_id: str
    level: Level
    params: dict
    origin: str  # core | profile:<file> | project:<file>


def resolve_rules(
    profile: Profile | None,
    manifest_overrides: dict | None,
    project_file: Path | None,
    collector: Collector,
) -> dict[str, EffectiveRule]:
    """核心默认 ← profile.rules ← overrides.rules；校验规则 ID 与级别合法性。"""
    result: dict[str, EffectiveRule] = {}
    for rid in get_all_ids():
        overrides: list[tuple[Level, str]] = []
        params: dict = {}
        if profile is not None:
            entry = profile.data.get("rules", {}).get(rid)
            if entry is not None and isinstance(entry, dict):
                lvl = parse_level(entry.get("level", get(rid).default.value))
                overrides.append((lvl, _origin(profile, rid)))
                params.update(entry.get("params", {}))
        if manifest_overrides:
            entry = manifest_overrides.get(rid)
            if entry is not None and isinstance(entry, dict) and "level" in entry:
                lvl = _level_of(rid, entry, collector, _project_origin(project_file, rid))
                if lvl is not None:
                    overrides.append((lvl, _project_origin(project_file, rid)))
                    params.update(entry.get("params", {}))
        try:
            r = resolve_level(rid, overrides)
        except LevelLocked as exc:
            collector.add(
                Diagnostic(
                    "CFG/RULE-LEVEL-LOCKED",
                    get("CFG/RULE-LEVEL-LOCKED").default,
                    str(exc),
                    location=Location(file=str(project_file) if project_file else None),
                )
            )
            r = resolve_level(rid)
        result[rid] = EffectiveRule(rid, r.level, params, r.origin)
    return result


def _origin(p: Profile, rid: str | None = None) -> str:
    """ADR 006：来源层精确到 file:line（能定位时）。

    内置：``profile:<builtin:zh-technical-report.toml>:78``；文件：``profile:/path/x.toml:12``。
    本文件没写的规则（经 extends 继承）报到**父** profile 的位置，不能落回本文件开头乱指。
    """
    if rid:
        cur: Profile | None = p
        while cur is not None:
            ln = _rule_line(cur, rid)
            if ln is not None:
                base = f"profile:{cur.path}" if cur.path else f"profile:<builtin:{cur.name}.toml>"
                return f"{base}:{ln}"
            cur = cur.parent
    return f"profile:{p.path}" if p.path else f"profile:<builtin:{p.name}.toml>"


def _rule_line(p: Profile, rid: str) -> int | None:
    """本 profile 文件里是否**自己**定义了该规则；是则返回行号，否则 None。"""
    if not p.raw or rid not in p.data.get("rules", {}):
        return None
    # 只有文件里真的有 [rules."X/Y"] 表头才算自己定义（避免 find_line 的开头回退）
    header = f'[rules."{rid}"]'
    if header not in p.raw:
        return None
    return find_line(p.raw, Issue(f"rules.{rid}.level", "", key="level", table=f'rules."{rid}"'))


def _project_origin(project_file: Path | None, rid: str) -> str:
    """项目覆盖的来源：``project:<document.toml>:<行>``，与 profile 层一样精确到行（ADR 006）。

    定位 ``[overrides.rules."X/Y"]`` 表头下的 ``level =``。只有文件里真有这个表头才找行号——
    find_line 找不到表头会回退到文件开头，不能让它乱指。
    """
    if project_file is None:
        return "project:<unknown>"
    base = f"project:{project_file}"
    try:
        raw = read_text(Path(project_file))
    except OSError:
        return base
    header = f'[overrides.rules."{rid}"]'
    if header not in raw:
        return base
    ln = find_line(
        raw,
        Issue(f"overrides.rules.{rid}.level", "", key="level", table=f'overrides.rules."{rid}"'),
    )
    return f"{base}:{ln}" if ln else base


def _level_of(rid: str, entry: object, collector: Collector, origin: str) -> Level | None:
    if not isinstance(entry, dict) or "level" not in entry:
        collector.add(
            Diagnostic(
                "CFG/RULE-LEVEL-INVALID",
                get("CFG/RULE-LEVEL-INVALID").default,
                f"{rid} 的覆盖缺少 level",
                location=None,
            )
        )
        return None
    try:
        return parse_level(entry["level"])
    except ValueError as exc:
        collector.add(
            Diagnostic(
                "CFG/RULE-LEVEL-INVALID",
                get("CFG/RULE-LEVEL-INVALID").default,
                f"{rid}：{exc}",
                location=None,
            )
        )
        return None


def check_unknown_rules(
    profile: Profile | None, manifest_overrides: dict | None, collector: Collector
) -> None:
    for source, rules in (
        ("profile", profile.data.get("rules", {}) if profile else {}),
        ("project", manifest_overrides or {}),
    ):
        for rid in rules:
            try:
                get(rid)
            except KeyError:
                collector.add(
                    Diagnostic(
                        "CFG/RULE-UNKNOWN",
                        get("CFG/RULE-UNKNOWN").default,
                        f"{source} 覆盖了不存在的规则 {rid!r}",
                        suggestion="docxmgr rules list 查看全部规则 ID",
                    )
                )


def get_all_ids() -> list[str]:
    from .. import rules_builtin  # noqa: F401  确保内置规则已登记
    from ..rules import known_ids

    return known_ids()
