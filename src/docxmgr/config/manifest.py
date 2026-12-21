"""项目清单 document.toml：结构定义 + 加载 + 语义校验。"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from ..diagnostics import Collector, Diagnostic, Location
from ..rules import get
from .common import ROLE_DEF
from .schema import (
    ID_SLUG,
    SLUG,
    Bool,
    DictOf,
    Enum,
    FileSchema,
    Int,
    ListOf,
    Str,
    Table,
    Union,
)
from .toml_io import issue_diagnostics, load_toml

PART = Table(
    {
        "role": Str(SLUG, required=True),
        "id": Str(ID_SLUG),
        "source": Str(),
        "title": Str(),
        "label": Str(),  # 附录等显式标签（如 "A"）
        "numbered": Bool(),  # 覆盖角色的 numbered
    }
)

LEVEL = Union(
    (Enum(("error", "warn", "info", "off")), Table({}, closed=False))
)  # 级别或 {level, params}

OVERRIDE_RULE = Table(
    {
        "level": Enum(("error", "warn", "info", "off")),
        "params": Table({}, closed=False),
    }
)

MANIFEST_SCHEMA = FileSchema(
    "document",
    (1,),
    {
        "project": Table(
            {
                "id": Str(SLUG, required=True),
                "title": Str(required=True),
                "language": Str(default="zh-CN"),
                "description": Str(),
            }
        ),
        "profile": Table(
            {
                "name": Str(SLUG),  # 内置 profile 名
                "path": Str(),  # 或自定义 profile 文件（二者恰一）
                "version": Str(),  # 可选：锁定版本
            }
        ),
        "template": Table(
            {
                "path": Str(required=True),
                "sha256": Str(),
                "spec": Str(),  # 生成它的 template.toml
                "derived_from": Table(
                    {"path": Str(required=True), "sha256": Str(), "measured": Str()}
                ),
            }
        ),
        "meta": Table({}, closed=False),  # 封面/页眉元数据：自由键，值须为标量
        "assets": Table(
            {
                "manifest": Str(default="assets.toml"),
                "root": Str(default="assets"),
                "path_base": Enum(("file", "root", "assets"), default="file"),
            }
        ),
        "references": Table({"file": Str(default="references.toml"), "style": Str()}),
        "parts": ListOf(PART, min_len=1, required=True),
        "roles": DictOf(ROLE_DEF, key_pattern=SLUG),  # 项目自定义角色
        "overrides": Table(
            {
                "rules": DictOf(OVERRIDE_RULE, key_pattern=None),
                "terms": Table(
                    {
                        "forbidden": Table({}, closed=False),
                        "groups": ListOf(
                            Table({"preferred": Str(required=True), "aliases": ListOf(Str())})
                        ),
                    }
                ),
                "abbreviations": Table({"known": ListOf(Str()), "window_chars": Int(1)}),
                "meta_rules": DictOf(Table({}, closed=False)),
            }
        ),
        "ignore": ListOf(Str()),  # 不视为源稿的路径/glob（写作要点、过程稿）
    },
    doc="docx-manager 项目清单：角色部件顺序、profile 锁定、基准模板登记、元数据与项目级覆盖。",
)


@dataclass
class Part:
    role: str
    id: str | None = None
    source: str | None = None
    title: str | None = None
    label: str | None = None
    numbered: bool | None = None
    index: int = 0


@dataclass
class Manifest:
    path: Path
    root: Path
    raw: dict
    project_id: str = ""
    title: str = ""
    language: str = "zh-CN"
    profile_name: str | None = None
    profile_path: str | None = None
    profile_version: str | None = None
    template_path: Path | None = None
    template_sha256: str | None = None
    template_spec: str | None = None
    template_derived_from: dict | None = None
    meta: dict = field(default_factory=dict)
    assets_manifest: str = "assets.toml"
    assets_root: str = "assets"
    assets_path_base: str = "file"
    references_file: str | None = None
    references_style: str | None = None
    parts: list[Part] = field(default_factory=list)
    roles: dict = field(default_factory=dict)
    overrides: dict = field(default_factory=dict)
    ignore: list[str] = field(default_factory=list)


def _err(
    collector: Collector,
    rule_id: str,
    msg: str,
    *,
    file: str,
    line: int | None = None,
    expected=None,
    suggestion=None,
):
    rd = get(rule_id)
    collector.add(
        Diagnostic(
            rule_id,
            rd.default,
            msg,
            expected=expected,
            suggestion=suggestion,
            location=Location(file=file, line=line),
        )
    )


def load_manifest(path: Path, collector: Collector) -> Manifest | None:
    path = path.resolve()
    data = load_toml(path, collector, what="项目清单 ")
    if data is None:
        return None
    from .toml_io import read_text

    text = read_text(path)
    issues = MANIFEST_SCHEMA.validate(data)
    if issues:
        collector.extend(issue_diagnostics(issues, text=text, file=str(path)))
    m = Manifest(path=path, root=path.parent, raw=data)
    proj = data.get("project", {})
    m.project_id, m.title = proj.get("id", ""), proj.get("title", "")
    m.language = proj.get("language", "zh-CN")
    prof = data.get("profile", {})
    m.profile_name, m.profile_path, m.profile_version = (
        prof.get("name"),
        prof.get("path"),
        prof.get("version"),
    )
    if (m.profile_name is None) == (m.profile_path is None):
        _err(
            collector,
            "CFG/SCHEMA",
            "profile：须恰好在 name（内置 profile）与 path（自定义文件）中选一个",
            file=str(path),
            expected='name = "zh-technical-report" 或 path = "profile.toml"',
        )
    tpl = data.get("template", {})
    if "path" in tpl:
        m.template_path = tpl["path"]
    m.template_sha256 = tpl.get("sha256")
    m.template_spec = tpl.get("spec")
    m.template_derived_from = tpl.get("derived_from")
    if m.template_sha256 is not None and len(m.template_sha256) != 64:
        _err(
            collector,
            "CFG/SCHEMA",
            "template.sha256 应为 64 位十六进制",
            file=str(path),
            expected='sha256 = "<64 hex>"',
        )
    m.meta = data.get("meta", {})
    for k, v in m.meta.items():
        # 字符串列表是合法的：封面字段多行（参赛队员两行）。dict 仍禁止——嵌套结构没有渲染语义。
        if isinstance(v, dict) or (isinstance(v, list) and not all(isinstance(x, str) for x in v)):
            _err(
                collector,
                "CFG/SCHEMA",
                f"meta.{k} 的值应为字符串/数字/布尔（或字符串列表）",
                file=str(path),
            )
    assets = data.get("assets", {})
    m.assets_manifest = assets.get("manifest", "assets.toml")
    m.assets_root = assets.get("root", "assets")
    m.assets_path_base = assets.get("path_base", "file")
    refs = data.get("references", {})
    m.references_file = refs.get("file")
    m.references_style = refs.get("style")
    m.roles = data.get("roles", {})
    m.overrides = data.get("overrides", {})
    m.ignore = data.get("ignore", [])

    seen: dict[str, int] = {}
    for i, p in enumerate(data.get("parts", [])):
        part = Part(
            role=p["role"],
            id=p.get("id"),
            source=p.get("source"),
            title=p.get("title"),
            label=p.get("label"),
            numbered=p.get("numbered"),
            index=i,
        )
        m.parts.append(part)
        if part.id is not None:
            if part.id in seen:
                _err(
                    collector,
                    "CFG/DUP-PART-ID",
                    f"parts[{i}].id = {part.id!r} 与 parts[{seen[part.id]}] 重复",
                    file=str(path),
                )
            else:
                seen[part.id] = i
        if part.source is not None and part.source:
            src = _resolve_in_root(m.root, part.source)
            if src is None:
                _err(
                    collector,
                    "CFG/PATH-ESCAPES-ROOT",
                    f"parts[{i}].source = {part.source!r} 越出项目根",
                    file=str(path),
                    expected="相对项目根的路径，不含 ..",
                )
            elif not src.is_file():
                _err(
                    collector,
                    "CFG/FILE-NOT-FOUND",
                    f"parts[{i}].source = {part.source!r} 不存在",
                    file=str(path),
                )
    if m.template_path is not None:
        tpl_path = _resolve_in_root(m.root, m.template_path)
        if tpl_path is None:
            _err(
                collector,
                "CFG/PATH-ESCAPES-ROOT",
                f"template.path = {m.template_path!r} 越出项目根",
                file=str(path),
            )
        else:
            m.template_path = tpl_path
            if not tpl_path.is_file():
                _err(
                    collector,
                    "CFG/FILE-NOT-FOUND",
                    f"template.path = {m.template_path!r} 不存在",
                    file=str(path),
                )
    return m


def _resolve_in_root(root: Path, rel: str) -> Path | None:
    """相对路径解析并确保仍在 root 内；返回绝对路径或 None（越界）。"""
    p = Path(rel)
    if p.is_absolute() or p.drive or p.root:
        return None
    try:
        target = (root / p).resolve()
        target.relative_to(root)
    except (ValueError, OSError):
        return None
    return target


def check_template_hash(m: Manifest, collector: Collector, actual_sha256: str | None) -> None:
    if m.template_sha256 and actual_sha256 and actual_sha256.lower() != m.template_sha256.lower():
        _err(
            collector,
            "CFG/TEMPLATE-HASH-MISMATCH",
            f"基准模板 {m.template_path} 的 sha256 为 {actual_sha256[:12]}…，与清单登记的 {m.template_sha256[:12]}… 不符（母版被替换或损坏）",
            file=str(m.path),
            expected=m.template_sha256,
            suggestion="若确属有意更换模板，请更新清单 sha256 并记录来源与版本",
        )
